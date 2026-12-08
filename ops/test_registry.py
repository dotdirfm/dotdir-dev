import hashlib, json, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from import_vsix import publish
from theme import build


class Registry(unittest.TestCase):
    def test_yaml_only_package(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "example.dotdirext"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("extension/icon.png", b"icon fixture")
                z.writestr("extension/extension.yaml", "format: 1\napi_version: 1\nid: dotdirfm.example\nname: Example\nversion: 1.0.0\nruntime: declarative\n")
                z.writestr("extension.vsixmanifest", '<PackageManifest><Metadata><Identity Publisher="dotdirfm" Id="example" Version="1.0.0"/></Metadata></PackageManifest>')
            publish(archive, root / "db", root / "packages")
            dest = root / "packages/example/1.0.0"
            self.assertEqual(json.loads((dest / "package.json").read_bytes())["displayName"], "Example")
            self.assertEqual((dest / "icon.png").read_bytes(), b"icon fixture")
            self.assertEqual(json.loads((dest / "package.json").read_bytes())["icon"], "icon.png")
            self.assertEqual((dest / "example.dotdirext").read_bytes(), archive.read_bytes())
            with zipfile.ZipFile(archive, "a") as z:
                z.writestr("extension/package.json", "{}")
            with self.assertRaises(ValueError):
                publish(archive, root / "db", root / "packages")

    def test_adapter_metadata(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "adapter.dotdirext"
            adapter = dict(format="vsix", runtime="node", protocols=[1])
            manifest = dict(publisher="dotdirfm", name="vscode-adapter", version="1.0.0",
                            dotdirAdapter={}, contributes=dict(extensionAdapters=[dict(adapter, main="adapter.mjs")]))
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("extension/package.json", json.dumps(manifest))
                z.writestr("extension.vsixmanifest", '<PackageManifest><Metadata><Identity Publisher="dotdirfm" Id="vscode-adapter" Version="1.0.0"/></Metadata></PackageManifest>')
            db = root / "registry.sqlite"
            publish(archive, db, root / "packages")
            with closing(sqlite3.connect(db)) as conn:
                entry = json.loads(conn.execute("select metadata from packages").fetchone()[0])
            self.assertEqual(entry["extensionAdapters"], [adapter])

    def test_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "theme.vsix"
            build(archive)
            db = root / "registry.sqlite"
            packages = root / "packages"
            publish(archive, db, packages)
            with closing(sqlite3.connect(db)) as conn:
                entry = json.loads(
                    conn.execute("select metadata from packages").fetchone()[0]
                )
            folder = packages / entry["name"] / entry["version"]
            self.assertTrue(entry["files"]["download"].endswith(".dotdirext"))
            self.assertEqual((folder / "midnight.dotdirext").read_bytes(), archive.read_bytes())
            self.assertEqual(
                (folder / "sha256.txt").read_text().strip(),
                hashlib.sha256(archive.read_bytes()).hexdigest(),
            )
            self.assertTrue((folder / "README.md").exists())
            with self.assertRaises(sqlite3.IntegrityError):
                publish(archive, db, packages)

    def test_platform_variants_preserve_universal(self):
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "registry.sqlite"
            packages = root / "packages"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute(
                    "CREATE TABLE packages(name TEXT,major INTEGER,minor INTEGER,patch INTEGER,metadata TEXT,PRIMARY KEY(name,major,minor,patch))"
                )
                conn.execute("INSERT INTO packages VALUES('old',1,0,0,'{}')")
            build(root / "base.vsix")
            publish(root / "base.vsix", db, packages)
            for target in ["linux-x64", "win32-x64", "../bad"]:
                path = root / "target.vsix"
                with zipfile.ZipFile(root / "base.vsix") as src, zipfile.ZipFile(
                    path, "w"
                ) as dst:
                    for name in src.namelist():
                        data = src.read(name)
                        if name == "extension.vsixmanifest":
                            data = data.replace(
                                b"<Identity ",
                                f'<Identity TargetPlatform="{target}" '.encode(),
                            )
                        dst.writestr(name, data)
                if target.startswith("."):
                    with self.assertRaises(ValueError):
                        publish(path, db, packages)
                else:
                    publish(path, db, packages)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(
                    conn.execute(
                        "select platform from packages where name='old'"
                    ).fetchone()[0],
                    "universal",
                )
                urls = [
                    json.loads(row[0])["files"]["download"]
                    for row in conn.execute(
                        "select metadata from packages where name='midnight'"
                    )
                ]
                self.assertEqual(len(set(urls)), 3)
                for url in urls:
                    self.assertTrue((packages / url.split("/api/files/")[1]).is_file())
