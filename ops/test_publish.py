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
        url = ET.parse(root/'sitemap.xml').findtext('.//{*}loc')
        self.assertEqual(url, 'https://dotdir.dev/')
        self.assertIn(f'rel="canonical" href="{url}"', page)
        self.assertIn(f'Sitemap: {url}sitemap.xml', (root/'robots.txt').read_text())
        for name in ['favicon.ico','favicon-96.png','apple-touch-icon.png','share.jpg']:
            self.assertIn('/'+name,page)
            self.assertGreater((root/name).stat().st_size,0)
