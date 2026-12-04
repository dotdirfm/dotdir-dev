"""Render the public manual from one pinned DotDir revision. Never run checkout code."""

import os, posixpath, re, subprocess
from html import escape
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from markdown_it import MarkdownIt

ROOT = Path("/srv/dotdir")


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


SITE = "https://dotdir.dev"
APP = "https://github.com/dotdirfm/dotdir2"
GUIDE = "docs/guide.md"
SCREENSHOT = re.compile(r"docs/features/images/[a-z0-9-]+\.png")
STYLE = """
.manual{padding:36px 0 64px;display:grid;grid-template-columns:minmax(180px,245px) minmax(0,1fr);gap:5vw;align-items:start}
.manual aside{position:sticky;top:20px;max-height:calc(100vh - 44px);overflow:auto;padding:0 12px 18px 0;font:14px/1.6 var(--mono)}
.manual aside a{display:block;padding:4px 0;text-decoration:none}
.manual aside .sub{padding-left:14px;font-size:13px;color:#c5dfef}
.manual aside a:hover,.manual article a{color:var(--gold)}
.manual summary{cursor:pointer;display:block;color:var(--gold);margin:0 0 8px}
.manual aside hr{border:0;border-top:1px solid var(--line);margin:18px 0}
.manual article{min-width:0;max-width:760px;line-height:1.65;overflow-wrap:anywhere}
.manual article h1{font:clamp(34px,5vw,56px)/1.12 Georgia,serif;letter-spacing:-.03em;margin:16px 0 24px}
.manual h2,.manual h3{scroll-margin-top:24px;line-height:1.25;margin:2em 0 .7em}
.manual h2{border-top:1px solid var(--line);padding-top:1em;font:30px/1.25 Georgia,serif}
.manual :target{color:var(--gold)}
.manual code{font: .9em/1.55 var(--mono);background:#092a47;padding:.1em .25em}
.manual pre{overflow:auto;background:#092a47;padding:16px}
.manual pre code{padding:0}
.manual table{border-collapse:collapse;width:100%;font-size:.92em}
.manual td,.manual th{border:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:top}
.manual th{background:#092a47}
.manual img{display:block;max-width:100%;height:auto;margin:22px auto;border:1px solid var(--line);box-shadow:0 8px 24px #00193344}
.manual .source{font:13px/1.6 var(--mono);color:#c5dfef}
.manual li+li{margin-top:.45em}
@media(max-width:740px){.manual{display:block;padding-top:18px;font-size:16px}.manual aside{position:static;max-height:none}.manual td,.manual th{padding:6px}}
"""


def rewrite(link, source, routes, rev, image=False):
    u = urlsplit(link)
    if u.scheme or u.netloc:
        return link if u.scheme in ("https", "http", "mailto") else "#"
    if not u.path or u.path.startswith("/"):
        return link
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), u.path))
    if SCREENSHOT.fullmatch(path):
        return "/features/images/" + Path(path).name
    target = routes.get(path)
    if not target:
        target = (
            f"https://raw.githubusercontent.com/dotdirfm/dotdir2/{rev}/"
            if image
            else f"{APP}/blob/{rev}/"
        ) + path
    return target + urlunsplit(("", "", "", u.query, u.fragment))


def convert(source, text, routes, rev):
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    tokens = md.parse(text)
    toc = []
    used = set()
    title = summary = ""
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            name = tokens[i + 1].content
            if t.tag == "h1" and not title:
                title = name
            else:
                base = (
                    re.sub(r"[^\w -]", "", name.lower()).strip().replace(" ", "-")
                    or "section"
                )
                slug = base
                n = 0
                while slug in used:
                    n += 1
                    slug = f"{base}-{n}"
                used.add(slug)
                t.attrSet("id", slug)
                cls = "sub" if t.tag != "h2" else "top"
                toc.append(f'<a class="{cls}" href="#{slug}">{escape(name)}</a>')
        if t.type == "inline":
            if not summary and i and tokens[i - 1].type == "paragraph_open":
                summary = " ".join("".join(c.content for c in t.children).split())[:180]
            for child in t.children:
                for key in ("href", "src"):
                    if child.attrGet(key):
                        child.attrSet(
                            key,
                            rewrite(
                                child.attrGet(key), source, routes, rev, key == "src"
                            ),
                        )
    if not title:
        raise ValueError(f"Missing title in {source}")
    return title, summary, "".join(toc), md.renderer.render(tokens, md.options, {})


def build(home, sources, rev):
    routes = {GUIDE: "/docs/"}
    for path in sorted(sources):
        if re.fullmatch(r"docs/features/[a-z0-9-]+\.md", path):
            routes[path] = "/features/" + Path(path).stem + "/"
    pages = {routes[p]: convert(p, sources[p], routes, rev) for p in routes}
    titles = "".join(
        f'<a href="{url}">{escape(v[0])}</a>'
        for url, v in pages.items()
        if url != "/docs/"
    )
    cards = "".join(
        f'<h2><a href="{url}">{escape(v[0])}</a></h2><p>{escape(v[1])}</p>'
        for url, v in pages.items()
        if url != "/docs/"
    )
    pages["/features/"] = (
        "Feature guides",
        "Practical walkthroughs for working with files, Git, remote storage and extensions in DotDir.",
        "",
        "<h1>Feature guides</h1>" + cards,
    )
    prefix = home.split("<title>", 1)[0]
    chrome = (
        home[home.index("<style>") : home.index("<main>")]
        .replace("</style>", STYLE + "</style>")
        .replace("url(gears.jpg)", "url(/gears.jpg)")
        .replace("url(section.jpg)", "url(/section.jpg)")
    )
    footer = home[home.index("<footer>") :]
    out = {}
    for url, (title, description, toc, body) in pages.items():
        if url == "/docs/":
            description = "The DotDir manual covers keyboard shortcuts, file panels, remote connections, extensions, workspace trust and building from source."
        title = escape(title) + " — DotDir"
        source = next((p for p, u in routes.items() if u == url), "docs/features")
        kind = "tree" if url == "/features/" else "blob"
        links = (
            '<a href="/docs/">Manual</a><a href="/features/">Feature guides</a>'
            + titles
        )
        nav = (toc + "<hr>" if toc else "") + links
        out[url.strip("/") + "/index.html"] = f'''{prefix}<title>{title}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{SITE}{url}">
<link rel="icon" href="/favicon.ico"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta property="og:title" content="{title}"><meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{SITE}{url}"><meta property="og:image" content="{SITE}/share.jpg">
<meta name="twitter:card" content="summary_large_image">
{chrome}<main class="manual"><aside aria-label="Contents"><details open><summary>Contents</summary>{nav}</details><script>if(matchMedia('(max-width:740px)').matches)document.currentScript.previousElementSibling.open=false</script></aside>
<article><div class="source">From <a href="{APP}/{kind}/{rev}/{source}">main · {rev[:8]}</a> · May include unreleased changes</div>
{body}<p><a href="#">Back to top ↑</a></p></article></main>{footer}'''.encode()
    urls = "".join(f"<url><loc>{SITE}{url}</loc></url>" for url in ["/", *pages])
    out["sitemap.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'.encode()
    )
    return out


def sync(root=ROOT, repo=APP + ".git"):
    cache = root / "manual.git"
    site = root / "site"
    if not cache.exists():
        subprocess.run(["git", "init", "--bare", cache], check=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", cache, *args]).decode().strip()

    if "origin" not in git("remote").splitlines():
        git("remote", "add", "origin", repo)
    git("config", "remote.origin.promisor", "true")
    git("config", "remote.origin.partialclonefilter", "blob:none")
    head = git("ls-remote", "--exit-code", "origin", "refs/heads/main").split()[0]
    marker = site / "docs/revision.txt"
    if (
        marker.exists()
        and marker.read_text().strip() == head
        and all(
            marker.stat().st_mtime_ns > p.stat().st_mtime_ns
            for p in (site / "index.html", Path(__file__))
        )
        and (site / "sitemap.xml").exists()
    ):
        return
    git(
        "fetch",
        "--no-tags",
        "--depth=1",
        "--filter=blob:none",
        "origin",
        "refs/heads/main",
    )
    rev = git("rev-parse", "FETCH_HEAD")
    files = git("ls-tree", "-r", "--name-only", rev, "docs/features").splitlines()
    paths = [GUIDE] + [
        p for p in files if re.fullmatch(r"docs/features/[a-z0-9-]+\.md", p)
    ]
    sources = {p: git("show", rev + ":" + p) for p in paths}
    images = {}
    for source in files:
        if SCREENSHOT.fullmatch(source):
            data = subprocess.check_output(
                ["git", "-C", cache, "show", rev + ":" + source]
            )
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid screenshot " + source)
            images["features/images/" + Path(source).name] = data
    output = images | build((site / "index.html").read_text(), sources, rev)
    for name, data in output.items():
        path = site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            write(path, data)
    for old in (site / "features").glob("*/index.html"):
        if (
            re.fullmatch("[a-z0-9-]+", old.parent.name)
            and str(old.relative_to(site)) not in output
        ):
            old.unlink()
    write(site / "docs/revision.txt", (rev + "\n").encode())


if __name__ == "__main__":
    os.umask(0o022)
    sync()
