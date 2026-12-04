import hashlib, tempfile, unittest
from pathlib import Path
from publish import FILES, render, verify

class Publishing(unittest.TestCase):
    def test_page(self):
        page = render(Path('public/index.html').read_text(),'v1.2.3')
        for name in FILES:
            self.assertIn('/v1.2.3/'+name,page)
        with self.assertRaises(ValueError):
            render(page,'../bad')

    def test_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assets = {}
            for name in FILES:
                (root/name).write_bytes(b'package')
                assets[name] = dict(digest='sha256:'+hashlib.sha256(b'package').hexdigest())
            self.assertEqual(len(verify(root,assets).splitlines()),3)
            (root/name).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                verify(root,assets)

    def test_discovery(self):
        import json, xml.etree.ElementTree as ET
        root = Path('public')
        page = render((root/'index.html').read_text(), 'v1.2.3')
        metadata = json.loads(page.split('<script type="application/ld+json">')[1].split('</script>')[0])
        self.assertEqual(metadata['@graph'][1]['softwareVersion'], 'v1.2.3')
        url = 'https://dotdir.dev/'
        self.assertEqual(url, 'https://dotdir.dev/')
        self.assertIn(f'rel="canonical" href="{url}"', page)
        self.assertIn(f'Sitemap: {url}sitemap.xml', (root/'robots.txt').read_text())
        for name in ['favicon.ico','favicon-96.png','apple-touch-icon.png','share.jpg']:
            self.assertIn('/'+name,page)
            self.assertGreater((root/name).stat().st_size,0)

    def test_signed_feed_rejects_modified_payload(self):
        import base64, json, subprocess
        from unittest.mock import patch
        import publish
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root/'v1.2.3'
            dest.mkdir()
            key = root/'key'
            subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',key],check=True)
            subprocess.run(['openssl','pkey','-in',key,'-pubout','-out',root/'update-public.pem'],check=True)
            packages = {}
            for name in FILES:
                (dest/name).write_bytes(b'abc')
                packages[name] = dict(size=3,sha256=publish.digest(dest/name))
            payload = json.dumps(dict(product='dev.dotdir.native',channel='stable',version='1.2.3',packages=packages))
            (root/'payload').write_text(payload)
            sig = subprocess.check_output(['openssl','pkeyutl','-sign','-rawin','-inkey',key,'-in',root/'payload'])
            raw = json.dumps(dict(payload=payload,signature=base64.b64encode(sig).decode())).encode()
            with patch.object(publish,'__file__',str(root/'publish.py')):
                publish.publish_feed(dest,dest.name,raw)
                with self.assertRaises(subprocess.CalledProcessError):
                    publish.publish_feed(dest,dest.name,raw.replace(b'1.2.3',b'2.0.0'))
                (dest/next(iter(FILES))).write_bytes(b'xyz')
                with self.assertRaises(ValueError):
                    publish.publish_feed(dest,dest.name,raw)
                self.assertEqual((root/'updates/stable.json').read_bytes(),raw)
