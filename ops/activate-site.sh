#!/bin/bash
# Only copy finished static output. Never follow links supplied by the builder.
set -euo pipefail
cd /srv/dotdir
src=/var/cache/dotdir-web/dist
test -s "$src/build-id" || exit 0
cmp -s "$src/build-id" current/build-id && exit 0
next=$(mktemp -d web-XXXXXXXXXX)
rsync -rt --chmod=Du=rwx,Dgo=rx,Fu=rw,Fgo=r "$src/" "$next/"
chmod 755 "$next"
test -s "$next/index.html"
test -s "$next/pagefind/pagefind.js"
cmp "$next/revision.txt" site/revision.txt
old=$(readlink current)
ln -sfn "$next" pending
mv -Tf pending current
for dir in web-*; do
  [[ "$dir" == "$next" || "$dir" == "$old" || ! -f "$dir/build-id" ]] || rm -rf "$dir"
done
