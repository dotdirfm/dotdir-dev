#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME/Library/Application Support/DotDir Backups"
tmp=$(mktemp ./snapshot.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o ConnectTimeout=15 -i "$HOME/.ssh/dotdir_backup" dotdeploy@185.245.107.17 |
 /usr/bin/openssl smime -encrypt -binary -aes256 -outform DER -out "$tmp" recipient.pem
/usr/bin/openssl smime -decrypt -binary -inform DER -in "$tmp" -inkey "$HOME/.ssh/dotdir_restore.pem" | tar tzf - >/dev/null
mv "$tmp" "snapshot-$(date +%F).der"
find . -name 'snapshot-*.der' -type f -mtime +29 -delete
