#!/bin/bash
# Run from the repository root after reviewing the server changes.
set -euo pipefail
host=185.245.107.17
key=${DOTDIR_KEY:-$HOME/.ssh/dotdir_server}
opts=(-i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes)
python3 -m unittest discover -s ops
rsync -a --exclude target -e "ssh -i $key -o StrictHostKeyChecking=yes" registry/ "dotdeploy@$host:registry/"
ssh "${opts[@]}" "dotdeploy@$host" 'cd registry && cargo test --locked -j1 && cargo build --locked -j1 && strip target/debug/dotdir-registry'
scp "${opts[@]}" ops/dotdir-registry.service "root@$host:/etc/systemd/system/"
scp "${opts[@]}" ops/import_vsix.py ops/export_backup.py "root@$host:/usr/local/lib/"
ssh "${opts[@]}" "root@$host" 'set -eu
install -m644 /usr/local/lib/export_backup.py /usr/local/lib/dotdir-export.py
install /home/dotdeploy/registry/target/debug/dotdir-registry /usr/local/bin/dotdir-registry.new
cp -p /usr/local/bin/dotdir-registry /usr/local/bin/dotdir-registry.previous
mv /usr/local/bin/dotdir-registry.new /usr/local/bin/dotdir-registry
systemctl daemon-reload
systemctl restart dotdir-registry
if ! curl --retry 4 --retry-connrefused -fsS http://127.0.0.1:8317/api/-/search; then
 mv /usr/local/bin/dotdir-registry.previous /usr/local/bin/dotdir-registry
 systemctl restart dotdir-registry
 exit 1
fi'
