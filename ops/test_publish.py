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
