# dotdir.dev

The website and release mirror for [DotDir](https://github.com/dotdirfm/dotdir2).

Edit public/index.html and run `python3 -m unittest discover -s ops` with Python 3.11 or newer. Merge to main to publish. Revert the commit to roll back.

Every three minutes the Ubuntu server reads two static files from main and checks the latest stable GitHub release. It verifies all three SHA-256 digests before publishing versioned packages. Previously published versions stay available. Treat published tags as immutable. Monitor free disk space.

Actions tests pull requests and verifies the live revision after merge. Publication runs independently, even when Actions is unavailable. Tests do not gate direct pushes. No SSH credentials are stored in GitHub.

## Operations

Caddy serves /srv/dotdir/site and /srv/dotdir/downloads on their respective domains. The dotdeploy account owns the working directory. Install ops/publish.py as /usr/local/lib/dotdir-publish.py and both systemd units under /etc/systemd/system. Run systemctl daemon-reload and systemctl enable --now dotdir-publish.timer. Repeat installation when changing server code. The server never executes scripts from the fetched branch.

Run systemctl start dotdir-publish for immediate publication. Inspect journalctl -u dotdir-publish on failure. Check https://dotdir.dev/revision.txt against main.

The extension registry is a separate service planned for extensions.dotdir.dev.
