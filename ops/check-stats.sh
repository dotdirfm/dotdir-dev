#!/bin/bash
# Run with the deployment version of Caddy before changing the log filter.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
cleanup() {
    if [[ -n ${pid:-} ]]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT
mkdir "$tmp/updates"
echo feed >"$tmp/updates/stable.json"
echo package >"$tmp/other"
url=http://127.0.0.1:18425
{
    printf '{\n admin off\n}\n'
    sed -n '/^downloads.dotdir.dev {/,$p' Caddyfile |
        sed "s|downloads.dotdir.dev {|$url {|;s|/run/dotdir-counts|$tmp|;s|/srv/dotdir/downloads|$tmp|"
} >"$tmp/Caddyfile"
caddy run --config "$tmp/Caddyfile" >"$tmp/process.log" 2>&1 &
pid=$!
curl --retry 3 --retry-connrefused -fsS -A Browser "$url/updates/stable.json" >/dev/null
curl -fsSI -A DotDir "$url/updates/stable.json" >/dev/null
curl -fsS -A DotDir "$url/other" >/dev/null
curl -fsS -A DotDir -H 'X-Test: private-canary' "$url/updates/stable.json?private-canary" >/dev/null
kill "$pid"
wait "$pid" || true
unset pid
python3 - "$tmp" <<'PY'
import json, sys, time
from pathlib import Path
import stats

root = Path(sys.argv[1])
record = json.loads((root / "checks.log").read_text())
assert record["status"] == 200
assert not {"request", "resp_headers", "user_id"}.intersection(record)
assert "127.0.0.1" not in str(record)
assert "private-canary" not in str(record) + (root / "process.log").read_text()
stats.update(root, root, "test", int(time.time()) // 60 + 1)
assert "Last 6 hours</h2><strong>1</strong>" in (root / "public/index.html").read_text()
print("One redacted update check counted")
PY
