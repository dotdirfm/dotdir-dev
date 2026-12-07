#!/bin/bash
# Run as the isolated web builder. Only the build cache is writable.
set -euo pipefail
cd /var/cache/dotdir-web
export PATH=/opt/node-v24.18.0-linux-x64/bin:$PATH ASTRO_TELEMETRY_DISABLED=1 HOME=$PWD
site=/srv/dotdir/site
rev=$(cat "$site/revision.txt")
[[ $rev =~ ^[0-9a-f]{40}$ ]]
git -c safe.directory=/srv/dotdir/checkout.git -C /srv/dotdir/checkout.git archive "$rev" framework > source.tar
curl -fsS --max-time 25 'https://extensions.dotdir.dev/api/-/search?size=100&includeDownloadCounts=false' > catalog.json
key=$(cat source.tar catalog.json "$site"/{docs/,}revision.txt "$site/index.html" | sha256sum)
[ "$key" != "$(cat /srv/dotdir/current/build-id 2>/dev/null)" ] || exit 0
rm -rf src input public dist .astro
mkdir input
tar xf source.tar --strip-components=1
ln -s "$site" input/site
cp catalog.json input/
deps=$(sha256sum package-lock.json package.json)
if [[ "$deps" != "$(cat installed 2>/dev/null)" || ! -d node_modules ]]; then
  npm ci --no-audit --no-fund
  echo "$deps" > installed
fi
sh prepare.sh
npm run build
test -s dist/pagefind/pagefind.js
grep -q 'id="keyboard"' dist/docs/index.html
grep -q downloads.dotdir.dev dist/index.html
test "$(cat dist/revision.txt)" = "$rev"
echo "$key" >dist/build-id
