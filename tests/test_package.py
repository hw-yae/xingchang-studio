"""A personal workspace must never silently turn into a public release."""

import hashlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import package


class PackageTests(unittest.TestCase):
    def test_exact_sources_no_user_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in package.FILES:
                f = root / relative
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"approved\n")
            for path in [
                "projects/private/inputs/info.txt",
                ".work/extra.py",
                "deliveries/old.zip",
                ".env",
                ".git/config",
                "web/local.js",
                "tests/private.json",
                "skills/product-film/scripts/secret.py",
            ]:
                f = root / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"private")
            archive, signature = package.build(root, root / "deliveries")
            original = archive.read_bytes()
            self.assertEqual(signature.read_text().split()[0], hashlib.sha256(original).hexdigest())
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(z.namelist(), ["xingchang-studio/" + name for name in package.FILES])
                for name in z.namelist():
                    self.assertNotIn(b"private", z.read(name))
                    self.assertFalse(
                        {"..", ".git", "projects", "deliveries", ".work"} & set(name.split("/"))
                    )
            self.assertEqual(package.build(root, root / "deliveries")[0].read_bytes(), original)
            (root / "studio.py").write_bytes(b"changed")
            with self.assertRaises(FileExistsError):
                package.build(root, root / "deliveries")
            self.assertEqual(archive.read_bytes(), original)

    def test_manifest_and_ignore_list_match(self):
        root = package.ROOT
        allowed = [
            s[2:]
            for s in (root / ".gitignore").read_text(encoding="utf-8").splitlines()
            if s.startswith("!/") and not s.endswith("/")
        ]
        self.assertEqual(list(package.FILES), allowed)
        self.assertEqual(len(package.contents(root)), len(allowed))
        import studio

        self.assertEqual(package.VERSION, studio.VERSION)

    def test_missing_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                package.contents(Path(temp))
