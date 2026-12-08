import json
import unittest
import sync_extensions as mirror


class RegistryIndex(unittest.TestCase):
    def test_accepts_dotdir_packages_and_legacy_signed_releases(self):
        tag = "extension-font-v1.0.0"
        for suffix in ("dotdirext", "vsix"):
            files = {f"dotdirfm.font-1.0.0-{t}.{suffix}": "abc" for t in mirror.TARGETS}
            data = json.dumps(dict(format="dotdir.registry.v1", tag=tag, files=files))
            results = mirror.packages(tag, data)
            self.assertEqual({name for name, _, _ in results}, set(files))
            self.assertTrue(all(path.suffix == ".dotdirext" for _, path, _ in results))

    def test_adapter_release(self):
        tag = "extension-vscode-adapter-v1.0.0"
        files = {f"dotdirfm.vscode-adapter-1.0.0-{t}.vsix": "abc" for t in mirror.TARGETS}
        index = dict(format="dotdir.registry.v1", tag=tag, files=files)
        self.assertEqual(len(mirror.packages(tag, json.dumps(index))), 3)
        for name in ("../adapter", "-adapter", "adapter/other", "adapter..x"):
            self.assertIsNone(mirror.TAG.fullmatch(f"extension-{name}-v1.0.0"))

    def test_requires_exact_release_and_platform_set(self):
        tag = "extension-font-v1.0.0"
        files = {f"dotdirfm.font-1.0.0-{t}.vsix":"abc" for t in mirror.TARGETS}
        index = dict(format="dotdir.registry.v1", tag=tag, files=files)
        self.assertEqual(len(mirror.packages(tag,json.dumps(index))),3)
        with self.assertRaises(ValueError):
            mirror.packages("extension-pdf-v1.0.0",json.dumps(index))
        files["../other"] = files.pop(next(iter(files)))
        with self.assertRaises(ValueError):
            mirror.packages(tag,json.dumps(index))
