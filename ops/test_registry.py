import hashlib, json, sqlite3, tempfile, unittest
from pathlib import Path
from import_vsix import publish
from theme import build


class Registry(unittest.TestCase):
    def test_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "theme.vsix"
            build(archive)
            db = root / "registry.sqlite"
            packages = root / "packages"
            publish(archive, db, packages)
            with sqlite3.connect(db) as conn:
                entry = json.loads(
                    conn.execute("select metadata from packages").fetchone()[0]
                )
            folder = packages / entry["name"] / entry["version"]
            self.assertEqual(
                (folder / "sha256.txt").read_text().strip(),
                hashlib.sha256(archive.read_bytes()).hexdigest(),
            )
            self.assertTrue((folder / "README.md").exists())
            with self.assertRaises(sqlite3.IntegrityError):
                publish(archive, db, packages)
