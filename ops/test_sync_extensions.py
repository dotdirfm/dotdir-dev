import json
import unittest
import sync_extensions as mirror


class RegistryIndex(unittest.TestCase):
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
