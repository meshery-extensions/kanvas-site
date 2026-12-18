import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('check_preview_links', Path(__file__).with_name('check-preview-links.py'))
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)

PREFIX = '/pr-preview/pr-7/'


class PreviewLinkTests(unittest.TestCase):
    def problems(self, html='', css=''):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'index.html').write_text(html)
            (Path(directory) / 'site.css').write_text(css)
            return links.check(directory, PREFIX)

    def test_accepts_relative_prefixed_external_and_protocol_relative_references(self):
        html = ('<a href="../">Home</a><img src="images/a.svg">'
                '<script src="/pr-preview/pr-7/scripts/main.js"></script>'
                '<a href="https://example.com/x">x</a><script src="//cdn.example/x.js"></script>'
                '<a href="/pr-preview/pr-7/">root</a>')
        css = "@font-face{src:url('../fonts/a.otf')} a{background:url(https://example.com/a.png)}"
        self.assertEqual(self.problems(html, css), [])

    def test_rejects_root_absolute_references_that_leave_the_preview(self):
        html = ('<link href="/favicons/a.png"><script src="/scripts/main.js"></script>'
                '<a href="/">Home</a><meta content="/favicons/browserconfig.xml">'
                '<img srcset="/images/a.webp 1x, images/b.webp 2x">')
        found = self.problems(html, "a{src:url('/fonts/a.otf')}")
        self.assertEqual(len(found), 6, found)


if __name__ == '__main__':
    unittest.main()
