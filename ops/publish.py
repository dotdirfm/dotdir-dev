"""Run as dotdeploy. Only static files are taken from the website checkout."""
import base64, hashlib, json, os, re, shutil, subprocess, tempfile, urllib.request
from pathlib import Path

ROOT = Path('/srv/dotdir')
REPO = 'https://github.com/dotdirfm/dotdir-dev.git'
API = 'https://api.github.com/repos/dotdirfm/dotdir/releases/latest'
FILES = {'DotDir-macOS-arm64.dmg':'macOS · Apple silicon',
         'DotDir-Windows-x64-Setup.exe':'Windows · x64',
         'DotDir-Linux-x86_64.AppImage':'Linux · x86-64'}

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def render(template, tag):
    if not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2}',tag):
        raise ValueError('Unexpected release tag')
    links = ''.join(f'<a href="https://downloads.dotdir.dev/{tag}/{name}">{label}</a>' for name,label in FILES.items())
    if '<!--downloads-->' not in template or '<!--version-->' not in template:
        raise ValueError('Missing release placeholders')
    return template.replace('<!--downloads-->',links).replace('<!--version-->',tag)

def write(path,data):
    if path.exists() and path.read_bytes() == data:
        return
    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(path)

def publish_feed(dest, tag, raw):
    if len(raw) > 65536:
        raise ValueError('Oversized update manifest')
    envelope = json.loads(raw)
    with tempfile.TemporaryDirectory() as tmp:
        data, sig = Path(tmp)/'data', Path(tmp)/'sig'
        data.write_bytes(envelope['payload'].encode())
        sig.write_bytes(base64.b64decode(envelope['signature'], validate=True))
        subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',
                        Path(__file__).with_name('update-public.pem'),'-in',data,'-sigfile',sig],check=True)
    expected = {n:dict(size=(dest/n).stat().st_size,sha256=digest(dest/n)) for n in FILES}
    if json.loads(envelope['payload']) != dict(product='dev.dotdir.native',channel='stable',version=tag[1:],packages=expected):
        raise ValueError('Signed feed does not match mirrored release')
    feed = dest.parent/'updates/stable.json'
    feed.parent.mkdir(exist_ok=True)
    write(feed,raw)

def publish():
    cache = ROOT/'checkout.git'
    if not cache.exists():
        subprocess.run(['git','init','--bare',cache],check=True)
    def git(*args):
        return subprocess.check_output(['git','-C',cache,*args])
    git('fetch','--depth=1',REPO,'refs/heads/deploy')
    rev = git('rev-parse','FETCH_HEAD').decode().strip()
    with urllib.request.urlopen(API,timeout=30) as response:
        release = json.load(response)
    tag = release['tag_name']
    html = render(git('show',rev+':public/index.html').decode(),tag)
    image = git('show',rev+':public/dotdir.png')
    assets = {a['name']:a for a in release['assets']}
    dest = ROOT/'downloads'/tag
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            stage = Path(tmp)/tag
            stage.mkdir()
            for name in FILES:
                url = f'https://github.com/dotdirfm/dotdir/releases/download/{tag}/{name}'
                with urllib.request.urlopen(url,timeout=90) as src,(stage/name).open('wb') as out:
                    shutil.copyfileobj(src,out)
            verify(stage,assets)
            stage.rename(dest)
    sums = verify(dest,assets)
    if 'stable.json' in assets:
        url = f'https://github.com/dotdirfm/dotdir/releases/download/{tag}/stable.json'
        with urllib.request.urlopen(url,timeout=30) as response:
            publish_feed(dest,tag,response.read(65537))
    write(dest/'SHA256SUMS',sums.encode())
    links = ''.join(f'<li><a href="{tag}/{n}">{n}</a></li>' for n in [*FILES,'SHA256SUMS'])
    write(ROOT/'downloads/index.html',f'<!doctype html><title>.dir - Downloads</title><link rel="icon" href="https://dotdir.dev/favicon-96.png?v=2"><h1>.dir {tag}</h1><ul>{links}</ul>'.encode())
    for name in ('gears.jpg','section.jpg','favicon.ico','favicon-96.png','apple-touch-icon.png',
                 'robots.txt','share.jpg'):
        write(ROOT/'site'/name,git('show',rev+':public/'+name))
    write(ROOT/'site/dotdir.png',image)
    write(ROOT/'site/index.html',html.encode())
    write(ROOT/'site/revision.txt',(rev+'\n').encode())

def verify(folder,assets):
    lines = []
    for name in FILES:
        actual = digest(folder/name)
        if assets[name]['digest'] != 'sha256:'+actual:
            raise ValueError('Release digest mismatch: '+name)
        lines.append(actual+'  '+name+'\n')
    return ''.join(lines)

if __name__ == '__main__':
    os.umask(0o022)
    publish()
