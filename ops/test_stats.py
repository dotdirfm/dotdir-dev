import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import stats


class Counts(unittest.TestCase):
    def test_windows_rotation_partial_lines_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "checks.log"

            def event(m, status=200):
                return json.dumps({"ts": m * 60 + 1, "status": status})

            log.write_text(
                "\n".join(
                    [
                        event(10000),
                        event(10001, 304),
                        event(10360),
                        event(10359, 404),
                        "bad",
                        event(10359),
                    ]
                )
            )
            stats.update(root, root, "boot", 10360)
            page = (root / "public/index.html").read_text()
            self.assertIn("Last 6 hours</h2><strong>2</strong>", page)
            with log.open("a") as f:
                f.write("\n")
            log.rename(root / "checks-old.log")
            log.write_text(event(10360) + "\n")
            for _ in range(2):
                stats.update(root, root, "boot", 10361)
            page = (root / "public/index.html").read_text()
            self.assertIn("Last 6 hours</h2><strong>4</strong>", page)
            self.assertIn("Last 24 hours</h2><strong>5</strong>", page)
            stats.update(root, root, "boot", 21000)
            with sqlite3.connect(root / "counts.sqlite") as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM checks").fetchone(), (0,)
                )
                self.assertEqual(
                    db.execute("SELECT start FROM coverage").fetchone(), (10000,)
                )

    def test_empty_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats.update(root, root, "boot", 10000)
            page = (root / "public/index.html").read_text()
            self.assertIn("noindex", page)
            self.assertIn("Partial period", page)
            self.assertIn("No coverage", page)
