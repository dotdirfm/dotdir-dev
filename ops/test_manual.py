import subprocess, tempfile, unittest
from pathlib import Path
from xml.etree import ElementTree
from manual import build, sync, GUIDE

HOME = Path("public/index.html").read_text()


class Manual(unittest.TestCase):
    def test_links_markup_and_sitemap(self):
        pages = build(
            HOME,
            {
                GUIDE: "# Manual\n\n## Keyboard\n\n[Git](features/git.md)\n\n<script>alert(1)</script>\n\n[Notes](architecture.md#api)\n\n|A|B|\n|-|-|\n|1|2|",
                "docs/features/git.md": "# Git\n\n[Keys](../guide.md#keyboard)",
                "docs/private.md": "secret",
            },
            "abc",
        )
        guide = pages["docs/index.html"].decode()
        for fragment in [
            'id="keyboard"',
            'href="/features/git/"',
            "blob/abc/docs/architecture.md#api",
            "<table>",
            "&lt;script&gt;",
        ]:
            self.assertIn(fragment, guide)
        self.assertNotIn("<script>alert", guide)
        self.assertIn(b'href="/docs/#keyboard"', pages["features/git/index.html"])
        self.assertEqual(len(ElementTree.fromstring(pages["sitemap.xml"])), 4)

    def test_sync_tracks_main_and_keeps_last_good_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "source"
            (repo / "docs").mkdir(parents=True)
            (root / "site").mkdir()
            (root / "site/index.html").write_text(HOME)

            def git(*args):
                subprocess.run(
                    ["git", "-C", repo, *args], check=True, capture_output=True
                )

            git("init", "-b", "main")

            def update(text):
                (repo / GUIDE).write_text(text)
                git("add", ".")
                git(
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.org",
                    "commit",
                    "-m",
                    "docs",
                )
                sync(root, repo.as_uri())

            images = repo / "docs/features/images"
            images.mkdir(parents=True)
            data = Path("public/favicon-96.png").read_bytes()
            (images / "sample.png").write_bytes(data)
            update(
                "# First\n\n[![Example](features/images/sample.png)](features/images/sample.png)"
            )
            self.assertEqual(
                (root / "site/features/images/sample.png").read_bytes(), data
            )
            page = (root / "site/docs/index.html").read_text()
            self.assertIn('src="/features/images/sample.png"', page)
            self.assertIn('href="/features/images/sample.png"', page)
            update("# Second")
            with self.assertRaises(ValueError):
                update("Missing title")
            self.assertIn(
                "<h1>Second</h1>", (root / "site/docs/index.html").read_text()
            )
