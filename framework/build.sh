#!/bin/bash
set -eu
cd /srv/dotdir/framework
export PATH=/opt/node-v24.18.0-linux-x64/bin:$PATH ASTRO_TELEMETRY_DISABLED=1
mkdir -p input
ln -sfn ../../site input/site
curl -fsS --max-time 25 'https://extensions.dotdir.dev/api/-/search?size=100&includeDownloadCounts=false' >input/catalog.json
key=$(cat input/catalog.json input/site/{docs/,}revision.txt input/site/index.html package-lock.json src/pages/*.astro src/*.astro src/style.css astro.config.mjs | sha256sum)
[ "$key" != "$(cat ../current/build-id 2>/dev/null)" ] || exit 0
rm -rf public
sh prepare.sh
npm run build
test -s dist/pagefind/pagefind.js
grep -q 'id="keyboard"' dist/docs/index.html
grep -q downloads.dotdir.dev dist/index.html
echo "$key" >dist/build-id
next=web-$(date +%s)
old=$(readlink ../current || true)
mv dist ../"$next"
ln -sfn "$next" ../pending
mv -Tf ../pending ../current
for dir in ../web-[0-9]*; do
 case "$dir" in "../$next"|"../$old") ;; *) [ ! -f "$dir/build-id" ] || rm -rf "$dir";; esac
done
