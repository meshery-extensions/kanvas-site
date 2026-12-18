import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('check_preview_links', Path(__file__).with_name('check-preview-links.py'))
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)

PREFIX = '/pr-preview/pr-7/'


class PreviewLinkTests(unittest.TestCase):
    def problems(self, files):
        with tempfile.TemporaryDirectory() as directory:
            for name, content in files.items():
                path = Path(directory, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            return links.check(directory, PREFIX)

    def site(self, home_head, about_head, css=''):
        return {
            'index.html': f'<html><head>{home_head}</head><a href=/pr-preview/pr-7/about/>About</a></html>',
            'about/index.html': f'<html><head>{about_head}</head><a href=/pr-preview/pr-7/>Home</a></html>',
            'scripts/main.js': '', 'images/a.svg': '<svg/>', 'fonts/a.otf': '', 'scss/site.css': css,
        }

    def test_accepts_links_that_resolve_inside_the_preview_from_home_and_nested_pages(self):
        files = self.site(
            '<script src=/pr-preview/pr-7/scripts/main.js></script><img src=/pr-preview/pr-7/images/a.svg>'
            '<link rel=stylesheet href=/pr-preview/pr-7/scss/site.css><a href=https://example.com/x>x</a>',
            '<script src=../scripts/main.js></script><img src=../images/a.svg><script src=//cdn.example/x.js></script>',
            "@font-face{src:url('../fonts/a.otf')} a{background:url(https://example.com/a.png)}")
        self.assertEqual(self.problems(files), [])

    def test_rejects_root_absolute_references_outside_the_preview(self):
        files = self.site('<link href="/favicons/a.png"><script src="/scripts/main.js"></script><a href="/">Home</a>',
                          '<img src=/images/a.svg>', "a{background:url('/fonts/a.otf')}")
        self.assertEqual(len(self.problems(files)), 5)

    def test_rejects_relative_links_that_duplicate_the_preview_mount_or_miss_the_build(self):
        files = self.site('<script src=./pr-preview/pr-7/scripts/main.js></script><img src=images/missing.svg>',
                          '<script src=../pr-preview/pr-7/scripts/main.js></script>')
        found = self.problems(files)
        self.assertEqual(len(found), 3, found)

    def test_fails_when_the_build_is_missing_or_has_no_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                links.check(Path(directory) / 'missing', PREFIX)
            with self.assertRaises(FileNotFoundError):
                links.check(directory, PREFIX)


    def test_follows_quoted_css_imports_inside_the_preview(self):
        valid = self.site('', '', '@import "shared.css";')
        valid['scss/shared.css'] = 'a{}'
        self.assertEqual(self.problems(valid), [])
        invalid = self.site('', '', '@import "/shared.css";')
        self.assertIn('outside', self.problems(invalid)[0])

    def test_normalizes_encoded_path_segments_before_the_prefix_check(self):
        files = self.site('<script src=/pr-preview/pr-7/%2e%2e/outside.js></script>', '')
        found = self.problems(files)
        self.assertEqual(len(found), 1)
        self.assertIn('outside', found[0])

    def test_ordinary_navigation_presence_is_not_a_claim(self):
        files = self.site('<a href=/pr-preview/pr-7/not-yet-built/>Future page</a>', '')
        self.assertEqual(self.problems(files), [])


if __name__ == '__main__':
    unittest.main()
