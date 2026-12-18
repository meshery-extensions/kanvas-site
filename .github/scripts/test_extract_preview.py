import hashlib
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

spec = importlib.util.spec_from_file_location('extract_preview', Path(__file__).with_name('extract-preview.py'))
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class PreviewArchiveTests(unittest.TestCase):
    def sample(self, directory, homepage=True):
        archive = Path(directory) / 'site.zip'
        with zipfile.ZipFile(archive, 'w') as zipped:
            if homepage:
                zipped.writestr('index.html', '<!doctype html><title>Preview fixture</title>')
            zipped.writestr('assets/site.css', 'body { color: black; }')
            zipped.writestr('robots.txt', 'User-agent: *\nAllow: /\n')
        return archive, 'sha256:' + hashlib.sha256(archive.read_bytes()).hexdigest()

    def test_extracts_expected_static_files_and_sets_robots(self):
        with tempfile.TemporaryDirectory() as directory:
            archive, digest = self.sample(directory)
            output = Path(directory) / 'preview'
            preview.extract(archive, output, digest)
            self.assertTrue((output / 'index.html').is_file())
            self.assertTrue((output / 'assets/site.css').is_file())
            self.assertIn('Disallow: /', (output / 'robots.txt').read_text())

    def test_requires_the_registered_digest_and_homepage(self):
        with tempfile.TemporaryDirectory() as directory:
            archive, digest = self.sample(directory, homepage=False)
            output = Path(directory) / 'preview'
            with self.assertRaisesRegex(ValueError, 'digest'):
                preview.extract(archive, output, 'sha256:' + 'a' * 64)
            with self.assertRaisesRegex(ValueError, 'homepage'):
                preview.extract(archive, output, digest)
            self.assertFalse(output.exists())

    def rejected(self, entries):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'site.zip'
            with zipfile.ZipFile(archive, 'w') as zipped:
                zipped.writestr('index.html', 'home')
                for name, data, attr in entries:
                    info = zipfile.ZipInfo(name)
                    if attr:
                        info.external_attr = attr << 16
                    zipped.writestr(info, data)
            digest = 'sha256:' + hashlib.sha256(archive.read_bytes()).hexdigest()
            output = Path(directory) / 'preview'
            with self.assertRaisesRegex(ValueError, 'unsupported'):
                preview.extract(archive, output, digest)

    def test_rejects_unsafe_entries(self):
        cases = {
            'traversal': [('../escape.txt', 'x', None)],
            'absolute': [('/etc/passwd', 'x', None)],
            'symlink': [('link', 'index.html', 0o120777)],
            'cname': [('CNAME', 'example.com', None)],
            'dotfile': [('.well-known/x', 'x', None)],
            'nested dotfile': [('assets/.env', 'x', None)],
            'backslash': [('a\\b', 'x', None)],
            'duplicate': [('a.txt', '1', None), ('a.txt', '2', None)],
        }
        for label, entries in cases.items():
            with self.subTest(label):
                self.rejected(entries)


if __name__ == '__main__':
    unittest.main()
