"""Stream a consistent SQLite snapshot and immutable package files over SSH."""

import sqlite3, sys, tarfile, tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    snapshot = Path(tmp) / "registry.sqlite"
    with (
        sqlite3.connect(
            "file:/var/lib/dotdir/registry.sqlite?mode=ro", uri=True
        ) as src,
        sqlite3.connect(snapshot) as dst,
    ):
        src.backup(dst)
        if dst.execute("pragma integrity_check").fetchone() != ("ok",):
            raise RuntimeError("SQLite integrity check failed")
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
        archive.add(snapshot, "registry.sqlite")
        archive.add("/srv/dotdir/packages", "packages")
        archive.add("/etc/caddy/Caddyfile", "Caddyfile")
