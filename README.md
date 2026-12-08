# dotdir.dev

The website and release mirror for [DotDir](https://github.com/dotdirfm/dotdir).

Edit public/index.html and install `markdown-it-py==3.0.0` in your Python environment. Run `python3 -m unittest discover -s ops` with Python 3.11 or newer. Merge to main to publish. Revert the commit to roll back.

Every three minutes the Ubuntu server reads static files from the tested deploy branch and checks the latest stable GitHub release. It verifies all three SHA-256 digests before publishing versioned packages. Previously published versions stay available. Treat published tags as immutable. Monitor free disk space.

Actions tests pull requests and verifies the live revision after merge. Publication runs independently, even when Actions is unavailable. Tests do not gate direct pushes. No SSH credentials are stored in GitHub.

## Operations

Caddy serves /srv/dotdir/site and /srv/dotdir/downloads on their respective domains. The dotdeploy account owns the working directory. Install ops/publish.py as /usr/local/lib/dotdir-publish.py and both systemd units under /etc/systemd/system. Run systemctl daemon-reload and systemctl enable --now dotdir-publish.timer. Repeat installation when changing server code. The publisher reads static files only. A separate unprivileged account builds the Astro framework from the same revision.

Run systemctl start dotdir-publish for immediate publication. Inspect journalctl -u dotdir-publish on failure. Check https://dotdir.dev/revision.txt against main.

## Documentation

Edit [the manual](https://github.com/dotdirfm/dotdir/blob/main/docs/guide.md) in the application repository. Add a walkthrough under `docs/features/<slug>.md` with a lowercase hyphenated filename, one H1 and a short introductory paragraph. Link between Markdown files using relative paths. Put cropped PNG screenshots in `docs/features/images/` using lowercase hyphenated filenames. Link the image to itself so readers can open it at full resolution. The renderer discovers feature pages, builds the index and sitemap, and links other repository files to the matching Git revision.

The server checks application main every three minutes, independently of releases and Actions. Pages show their source revision because main can lead the latest release. Compare /docs/revision.txt with the application commit. A failed fetch or render leaves the last rendered guide available.

On Ubuntu install git and python3-markdown-it. Install ops/manual.py under /usr/local/lib and ops/dotdir-manual.{service,timer} under /etc/systemd/system. After publishing the homepage, run systemctl daemon-reload and systemctl enable --now dotdir-manual.timer. Use systemctl start dotdir-manual for an immediate check. Inspect journalctl -u dotdir-manual if the revision falls behind.

## Extension registry

[Browse extensions](https://extensions.dotdir.dev/). The Rust service listens on loopback. The registry streams extension packages. Caddy serves other immutable files and falls back to static packages during a registry restart. SQLite holds package metadata and download totals. The Open VSX subset implements search, version queries and platform-specific release lookup. Only reviewed stable DotDir packages in the dotdirfm namespace are accepted. Native extensions publish automatically. Manual imports require SSH. Review code and redistribution rights before importing. There is no public upload endpoint.

With markdown-it-py installed, run `ops/deploy-registry.sh` locally to update the existing server after reviewing changes. It tests and builds as dotdeploy, replaces the binary and checks service health. Changes to ops/Caddyfile require separate validation and reload. CI checks the registry but has no administrative credentials.

Publish one `.dotdirext` package per platform with the same version and a distinct `Identity TargetPlatform` (for example `darwin-arm64`, `linux-x64`, or `win32-x64`). Omit the attribute for universal builds. Existing universal URLs remain valid. The catalog tries the Caddy `.dotdirext` alias and the signed GitHub release download, then falls back to the original registry URL while the server is transitioning. Search accepts `targetPlatform` and returns the newest compatible version, preferring an exact build on ties. The platform-specific detail endpoint returns only the requested build.

### Download counts

F11 and the registry detail pages use `downloadCount` across all versions and
platforms. The website reads `/api/extension-downloads` on page load, cached
for one minute. Its build requests `includeDownloadCounts=false` so downloads
alone never trigger an Astro rebuild.

A count records a package response streamed by the registry, including updates,
repeat requests and initial byte ranges. Both filename aliases count. HEAD,
later ranges, failed requests, checksums and metadata are excluded. The server
cannot confirm installation or distinguish users. Direct GitHub downloads,
offline fallback responses and downloads before rollout are absent. The
counter stores only the extension name and total in the backed-up registry
database. A failed counter write does not interrupt delivery.

For rollout, back up the binary, Caddyfile, builder and SQLite database. Install
the updated `ops/build-site.sh` in `/usr/local/lib` and deploy the registry first.
Check `http://127.0.0.1:8317/api/-/downloads`, validate the new Caddyfile before
reloading, then publish the website. Verify both package aliases against
`sha256.txt`. Each full verification GET counts. To roll back, restore Caddy
routing before reverting the binary. The extra SQLite table can stay in place.

### Manual theme publication

To publish a new Midnight version, bump midnight/package.json and run:

```sh
python3 ops/theme.py
scp -i ~/.ssh/dotdir_server midnight.dotdirext dotdeploy@185.245.107.17:
ssh -i ~/.ssh/dotdir_server dotdeploy@185.245.107.17 'python3 /usr/local/lib/import_vsix.py midnight.dotdirext'
```

## Recovery

The Mac launch agent runs at login and daily at 10:15 local time. It uses a forced-command SSH key to stream a SQLite snapshot, package directory and Caddy configuration. It keeps 30 days of encrypted archives in ~/Library/Application Support/DotDir Backups. Store a separate secure copy of ~/.ssh/dotdir_restore.pem. Without it the archives cannot be decrypted. Website sources and GitHub release binaries can be fetched again separately.

Restore to an empty private directory and verify before replacing production data:

```sh
openssl smime -decrypt -binary -inform DER -in "$archive" -inkey ~/.ssh/dotdir_restore.pem | tar xzf -
sqlite3 registry.sqlite 'pragma integrity_check'
```

Stop the registry and pause imports before restoring. Preserve the old database together with any WAL and SHM files separately. Restore registry.sqlite under /var/lib/dotdir and packages under /srv/dotdir with dotdeploy ownership. Validate Caddy configuration before reloading. Restart the service and verify search and a package checksum.

The gear and section drawings come from Joshua Rose’s *Mechanical Drawing Self-Taught*, digitized by [Project Gutenberg](https://www.gutenberg.org/ebooks/23319) (drawing-0213-1.jpg and drawing-0347-1.jpg). CSS reverses the ink and blends the lines into the grid.

## Website rendering

Astro and Starlight render the public site. The existing release and manual
timers supply HTML and images in /srv/dotdir/site. The web timer checks
those inputs and the registry every minute, builds the search index on
changes, then switches /srv/dotdir/current atomically. Failed builds leave
the last successful site in place. Package downloads and registry APIs
remain independent.

For local preview, copy /srv/dotdir/site into framework/input/site and save
https://extensions.dotdir.dev/api/-/search as framework/input/catalog.json.
From framework run `npm ci && sh prepare.sh && npm run build && npx astro preview`.
Use Node 24. To update the renderer, install the reviewed framework source
and lockfile in /srv/dotdir/framework, run npm ci as dotdeploy with the Node
installation specified in build.sh, then start dotdir-web.service. Install
the service and timer from ops and enable dotdir-web.timer. Never serve the
framework working directory. Only the generated output belongs under Caddy.

## Automated delivery

The Website workflow tests main and advances the deploy branch on success.
The server checks that branch every three minutes. A separate dotweb account
builds Astro when the framework, documentation, catalog or downloads change.
Only completed static output is activated. The workflow checks the live revision.

Install ops/build-site.sh and ops/activate-site.sh in /usr/local/lib, create a
system user named dotweb, and install the web and activate units in
/etc/systemd/system. Enable dotdir-web.timer. The builder needs read access
to the bare website checkout and site inputs, and writes to /var/cache/dotdir-web.

Native packages come from signed extension releases in dotdirfm/dotdir.
Install ops/sync_extensions.py beside import_vsix.py and update-public.pem in
/usr/local/lib. Install the extensions service and timer, run systemctl
daemon-reload and enable dotdir-extensions.timer with --now. The importer
checks the signed index and all three package hashes before importing.
Published versions are immutable. Use a new version for corrections.
Inspect journalctl -u dotdir-extensions for failures. No SSH key is stored in CI.

## Aggregate update counts

The unlisted [statistics page](https://dotdir.dev/stats/) is public. Do not put
private information there. It counts successful stable-feed GETs (200 or 304)
with the existing exact DotDir user agent. The six-hour total approximates
activity, not unique installations. The header is spoofable, frequent restarts
and manual checks inflate totals, and GitHub fallback traffic is absent.

Caddy 2.6 skips unrelated requests and deletes request and response metadata
before writing the counter log. Only redacted events (including precise time,
status, size and duration) remain in a size-limited RAM log under
`/run/dotdir-counts`. It rotates at 1 MiB with one previous file. No client
identifiers are collected by the counter. SQLite keeps seven days of minute
totals, the initial coverage time and log offsets. A reboot before aggregation
or prolonged downtime can lose counts. No data exists before deployment.
The static page has no analytics script, is excluded from indexing and shows
its refresh time. Counter failures cannot interrupt update downloads.

Install the counter on the Ubuntu host before reloading the Caddyfile. Back up
the live Caddyfile and compare it with the repository first. Run as root from
the repository root.

```sh
install -m644 ops/dotdir-stats.conf /etc/tmpfiles.d/
systemd-tmpfiles --create /etc/tmpfiles.d/dotdir-stats.conf
install -m644 ops/stats.py /usr/local/lib/dotdir-stats.py
install -m644 ops/dotdir-stats.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl start dotdir-stats.service
systemctl enable --now dotdir-stats.timer
install -m644 ops/Caddyfile /etc/caddy/Caddyfile
runuser -u caddy -- caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy
```

Check the page, the signed feed and the timer. When upgrading Caddy, verify
the skip directive and redaction with `ops/check-stats.sh` before reloading. To roll back,
restore and reload the previous Caddyfile and disable the timer.

### Adapter discovery

`GET /api/-/capabilities` lists supported download formats, checksum algorithms
and available adapter versions by platform. An empty adapters array means
none are published. Clients can also use ordinary package lookup on older
mirrors. Discovery provides hints only. Verify package signatures, local
policy and service compatibility independently before execution.

The registry importer needs PyYAML (Debian package `python3-yaml`) for YAML-only DotDir packages. Install it before updating the importer. Legacy VSIX packages remain supported.

### File support recommendations

`GET /api/-/recommendations?targetPlatform=linux-x64` returns version 1 of
the public matching index. It reads the newest compatible installed manifests.
Clients match files locally and request the same index regardless of what is
open. Language grammars, projections, viewers and archive suffixes contribute
automatically. Packages may also declare `contributes.fileRecommendations`,
an array of objects with a `kind` (highlight, language, formatter, viewer or
archive) and any of `language`, `extensions`, `filenames` or `mimetypes`.
These hints grant no permissions and do not install or activate providers.
