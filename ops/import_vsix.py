"""Import a reviewed DotDir extension package as the deployment user."""

import hashlib, json, re, shutil, sqlite3, sys, tempfile, zipfile
from pathlib import Path
from contextlib import closing
from xml.etree import ElementTree

PLATFORMS = {
    "universal",
    "darwin-arm64",
    "darwin-x64",
    "win32-x64",
    "win32-arm64",
    "win32-ia32",
    "linux-x64",
    "linux-arm64",
    "linux-armhf",
    "alpine-x64",
    "alpine-arm64",
}


def schema(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(packages)")}
    if columns and "platform" not in columns:
        db.execute("ALTER TABLE packages RENAME TO universal_packages")
    db.execute(
        "CREATE TABLE IF NOT EXISTS packages(name TEXT,major INTEGER,minor INTEGER,patch INTEGER,platform TEXT NOT NULL,metadata TEXT,PRIMARY KEY(name,major,minor,patch,platform))"
    )
    if columns and "platform" not in columns:
        db.execute(
            "INSERT INTO packages SELECT name,major,minor,patch,'universal',metadata FROM universal_packages"
        )
        db.execute("DROP TABLE universal_packages")


def publish(path, db_path, root):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if (
            len(names) != len(set(names))
            or sum(i.file_size for i in z.infolist()) > 512 * 1024**2
        ):
            raise ValueError("Duplicate entries or oversized archive")
        if any(".." in Path(n).parts or n.startswith("/") or "\\" in n for n in names):
            raise ValueError("Invalid archive path")
        if "extension/package.json" in names:
            manifest = z.read("extension/package.json")
            m = json.loads(manifest)
            if "extension/extension.yaml" in names and not m.get("dotdirManifestSha256"):
                raise ValueError("Ambiguous extension manifests")
        else:
            import yaml
            info = z.getinfo("extension/extension.yaml")
            if info.file_size > 256 * 1024:
                raise ValueError("Oversized extension manifest")
            declaration = yaml.safe_load(z.read(info))
            if declaration.get("format") != 1 or declaration.get("api_version") != 1:
                raise ValueError("Unsupported DotDir manifest")
            publisher, name = declaration["id"].split(".", 1)
            # The registry exposes a JSON discovery endpoint for all package types.
            # The original archive and its signed YAML bytes remain untouched.
            m = dict(publisher=publisher, name=name, version=declaration["version"],
                     displayName=declaration["name"], description=declaration.get("description") or "",
                     contributes=declaration.get("contributes", {}),
                     dotdirDependencies=declaration.get("dependencies", {}))
            if "extension/icon.png" in names:
                if z.getinfo("extension/icon.png").file_size > 2 * 1024 * 1024:
                    raise ValueError("Oversized extension icon")
                m["icon"] = "icon.png"
            if "native" in declaration:
                m["dotdirNative"] = declaration["native"]
            if "adapter" in declaration:
                m["dotdirAdapter"] = declaration["adapter"]
            if declaration.get("runtime") == "quickjs":
                m["dotdirQuickJs"] = declaration["main"]
            manifest = json.dumps(m).encode()
        name, version = m["name"], m["version"]
        if (
            m["publisher"] != "dotdirfm"
            or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,127}", name)
            or not re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", version)
        ):
            raise ValueError(
                "Expected dotdirfm publisher, lowercase name and stable version"
            )
        identity = ElementTree.fromstring(z.read("extension.vsixmanifest")).find(
            "./{*}Metadata/{*}Identity"
        )
        if (
            identity is None
            or [identity.get(k) for k in ("Publisher", "Id", "Version")]
            != ["dotdirfm", name, version]
            or identity.get("TargetPlatform", "universal") not in PLATFORMS
        ):
            raise ValueError("VSIX identity or platform mismatch")
        platform = identity.get("TargetPlatform", "universal")
        files = {
            "manifest": "package.json",
            "download": name + ".dotdirext",
            "sha256": "sha256.txt",
        }
        data = {"package.json": manifest}
        for n in names:
            if n.lower() == "extension/readme.md":
                files["readme"] = "README.md"
                data["README.md"] = z.read(n)
        if m.get("icon", "").lower().endswith(".png"):
            files["icon"] = "icon.png"
            data["icon.png"] = z.read("extension/" + m["icon"].removeprefix("./"))
    relative = (
        Path(name) / version
        if platform == "universal"
        else Path(name) / platform / version
    )
    base = f"https://extensions.dotdir.dev/api/files/{relative.as_posix()}/"
    entry = dict(
        namespace="dotdirfm",
        name=name,
        version=version,
        targetPlatform=platform,
        displayName=m.get("displayName", name),
        description=m.get("description", ""),
        files={k: base + v for k, v in files.items()},
    )
    # Discovery metadata only. Clients must verify the signature and protocol.
    if name == "vscode-adapter" and "dotdirAdapter" in m:
        entry["extensionAdapters"] = [
            {key: adapter[key] for key in ("format", "runtime", "protocols")}
            for adapter in m["contributes"]["extensionAdapters"]
        ]
    dest = root / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    with (
        closing(sqlite3.connect(db_path)) as db,
        db,
        tempfile.TemporaryDirectory(dir=root.parent) as tmp,
    ):
        db.execute("BEGIN IMMEDIATE")
        schema(db)
        stage = Path(tmp) / "package"
        stage.mkdir(mode=0o755)
        archive = stage / files["download"]
        shutil.copyfile(path, archive)
        with archive.open("rb") as f:
            data["sha256.txt"] = (
                hashlib.file_digest(f, "sha256").hexdigest() + "\n"
            ).encode()
        for key, value in data.items():
            (stage / key).write_bytes(value)
        db.execute(
            "INSERT INTO packages VALUES(?,?,?,?,?,?)",
            (name, *map(int, version.split(".")), platform, json.dumps(entry)),
        )
        if dest.exists():
            raise FileExistsError(dest)
        stage.rename(dest)


if __name__ == "__main__":
    publish(
        Path(sys.argv[1]),
        "/var/lib/dotdir/registry.sqlite",
        Path("/srv/dotdir/packages"),
    )
