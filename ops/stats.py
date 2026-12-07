"""Aggregate redacted Caddy records. The updater never waits for this job."""

import json
import os
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path


def ingest(db, logs, boot, minute):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS checks(minute INTEGER PRIMARY KEY, n INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS offsets(file TEXT PRIMARY KEY, pos INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS coverage(start INTEGER PRIMARY KEY);
    """)
    counts = Counter()
    seen = set()
    # Open active first. If rotation races us, a second pass will pick up the
    # new file. Count the renamed inode only once, even across timer restarts.
    for path in [logs / "checks.log", *logs.glob("checks-*.log")]:
        try:
            stream = path.open("rb")
        except FileNotFoundError:
            continue
        with stream:
            st = os.fstat(stream.fileno())
            key = f"{boot}/{st.st_dev}/{st.st_ino}"
            if key in seen:
                continue
            seen.add(key)
            row = db.execute("SELECT pos FROM offsets WHERE file=?", (key,)).fetchone()
            if row and row[0] <= st.st_size:
                stream.seek(row[0])
            pos = stream.tell()
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                pos += len(line)
                try:
                    record = json.loads(line)
                    bucket = int(record["ts"]) // 60
                    if (
                        record["status"] in (200, 304)
                        and minute - 10080 <= bucket <= minute + 1
                    ):
                        counts[bucket] += 1
                except (ValueError, KeyError, TypeError, OverflowError):
                    continue
            db.execute("INSERT OR REPLACE INTO offsets VALUES (?,?)", (key, pos))
    for (key,) in db.execute("SELECT file FROM offsets").fetchall():
        if key not in seen and seen:
            db.execute("DELETE FROM offsets WHERE file=?", (key,))
    db.executemany(
        "INSERT INTO checks VALUES (?,?) ON CONFLICT(minute) DO UPDATE SET n=n+excluded.n",
        counts.items(),
    )
    db.execute("DELETE FROM checks WHERE minute < ?", (minute - 10080,))
    if not db.execute("SELECT 1 FROM coverage").fetchone():
        db.execute("INSERT INTO coverage VALUES (?)", (min([minute, *counts]),))


def stamp(minute):
    return datetime.fromtimestamp(minute * 60, UTC).strftime("%d %b %Y %H:%M")


def render(db, end):
    (start,) = db.execute("SELECT start FROM coverage").fetchone()
    rows = dict(db.execute("SELECT minute,n FROM checks WHERE minute < ?", (end,)))

    def total(a, b):
        return sum(n for m, n in rows.items() if a <= m < b)

    cards = "".join(
        f"<section><h2>Last {label}</h2><strong>{total(end - span, end):,}</strong>"
        f"<small>{'Partial period' if end - span < start else 'Update checks'}</small></section>"
        for span, label in [(360, "6 hours"), (1440, "24 hours"), (10080, "7 days")]
    )
    hours = [(m, total(m, m + 60)) for m in range(end - 1440, end, 60)]
    peak = max(1, max(n for _, n in hours))
    bars = ""
    for m, n in hours:
        missing = m + 60 <= start
        label = "No coverage" if missing else f"{n:,} checks"
        bars += (
            f'<li title="{stamp(m)} UTC · {label}"><span>{("–" if missing else n)}</span>'
            f'<i style="height:{100 * n / peak:.2f}%"></i></li>'
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>.dir - Update checks</title>
<link rel="icon" href="/favicon.ico"><style>
*{{box-sizing:border-box}} body{{margin:0;color:#f2f7ff;background-color:#103858;
background-image:linear-gradient(#98caff12 1px,transparent 1px),linear-gradient(90deg,#98caff12 1px,transparent 1px);
background-size:24px 24px;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:900px;margin:auto;padding:clamp(18px,5vw,60px) 20px}}
a,h1,h2,strong,li{{font-family:ui-monospace,monospace}}a{{color:white;text-decoration:none;font-size:22px}}
a:before{{content:'● ';color:#ffb337}}h1{{font-size:clamp(26px,5vw,40px);margin:42px 0 0}}
p,small,footer{{color:#c6dded}}article{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px}}
section,figure{{margin:0;padding:20px;background:#0b2c49;border:1px solid #547692;border-radius:6px}}
h2{{font-size:16px;margin:0}}strong{{font-size:40px;display:block;color:#ffbb47}}
figure{{margin:18px 0}}ol{{display:flex;align-items:end;gap:4px;padding:0;height:148px;list-style:none;overflow-x:auto}}
li{{display:flex;flex:1;flex-direction:column;justify-content:end;text-align:center;height:112px;min-width:24px;font-size:12px}}
i{{display:block;background:#80cfff;min-height:2px}}figcaption{{display:flex;justify-content:space-between;color:#c6dded}}
footer{{margin-top:28px;font-size:14px}}p{{max-width:72ch}}
</style></head><body><main><a href="/">DotDir</a><h1>Update checks</h1>
<p>Successful requests for the stable update feed from clients identifying themselves as DotDir.
One installation can check several times. These counts cannot identify unique users.</p>
<article>{cards}</article>
<figure><h2>Checks per hour · last 24 hours</h2><ol>{bars}</ol>
<figcaption><span>24 hours ago</span><span>Latest complete minute</span></figcaption></figure>
<p>DotDir normally checks after startup and every six hours while active.
Manual checks count too. Offline use, disabled checks and requests sent directly to GitHub are invisible here.
A dash means counting had not started.</p>
<footer>Through {stamp(end)} UTC · Counting since {stamp(start)} UTC<br>
Refresh for the latest counts. This page updates every minute. The counter stores no IP addresses or installation identifiers.</footer>
</main></body></html>"""


def update(state, logs, boot, minute):
    with closing(sqlite3.connect(state / "counts.sqlite")) as db:
        with db:
            ingest(db, logs, boot, minute)
        html = render(db, minute)
    public = state / "public"
    public.mkdir(exist_ok=True)
    tmp = public / "index.tmp"
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(public / "index.html")


if __name__ == "__main__":
    update(
        Path("/var/lib/dotdir-stats"),
        Path("/run/dotdir-counts"),
        Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        int(time.time()) // 60,
    )
