"""Mirror signed native packages. Never execute release assets."""
import hashlib
import json
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from import_vsix import publish

REPO = "https://github.com/dotdirfm/dotdir/releases/download"
API = "https://api.github.com/repos/dotdirfm/dotdir/releases?per_page=100"
ROOT = Path("/srv/dotdir/packages")
DB = Path("/var/lib/dotdir/registry.sqlite")
KEY = Path("/usr/local/lib/update-public.pem")
TARGETS = ("darwin-arm64", "linux-x64", "win32-x64")


def fetch(url, limit):
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized download")
    return data


def packages(tag, data):
    match = re.fullmatch(r"extension-([a-z0-9_]+)-v([0-9]+\.[0-9]+\.[0-9]+)", tag)
    if not match:
        raise ValueError("Invalid extension tag")
    name, version = match.groups()
    index = json.loads(data)
    if index.get("format") != "dotdir.registry.v1" or index.get("tag") != tag:
        raise ValueError("Wrong signed registry index")
    files = index["files"]
    for extension in ("dotdirext", "vsix"):
        expected = {f"dotdirfm.{name}-{version}-{t}.{extension}": t for t in TARGETS}
        if files.keys() == expected.keys():
            return [
                (filename, ROOT / name / target / version / (name + ".dotdirext"), files[filename])
                for filename, target in expected.items()
            ]
    raise ValueError("Incomplete platform set")


def sync(tag, stamp):
    if stamp.exists():
        return
    url = f"{REPO}/{tag}/"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        index = folder/"index"
        sig = folder/"sig"
        index.write_bytes(fetch(url+"extensions.json", 8192))
        sig.write_bytes(fetch(url+"extensions.sig", 64))
        subprocess.run(["openssl","pkeyutl","-verify","-rawin","-pubin","-inkey",KEY,
                        "-in",index,"-sigfile",sig], check=True)
        pending = []
        for filename, dest, digest in packages(tag, index.read_bytes()):
            path = dest if dest.exists() else dest.with_suffix(".vsix")
            if not path.exists():
                path = folder / filename
                path.write_bytes(fetch(url+filename, 256 << 20))
                pending.append(path)
            with path.open("rb") as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest() != digest:
                    raise ValueError(f"Digest mismatch for {filename}")
        for path in pending:
            publish(path, DB, ROOT)
        stamp.touch()


def main():
    state = DB.parent/"imports"
    state.mkdir(exist_ok=True)
    failed = []
    for release in json.loads(fetch(API, 16 << 20)):
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] or not re.fullmatch(r"extension-[a-z0-9_]+-v\d+\.\d+\.\d+", tag):
            continue
        try:
            sync(tag, state/tag)
        except Exception as error:
            failed.append(f"{tag}: {error}")
    if failed:
        raise RuntimeError(failed)


if __name__ == "__main__":
    main()
