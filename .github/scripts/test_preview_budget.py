import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('budget', Path(__file__).with_name('check-preview-budget.py'))
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)


class PublishedBudgetTests(unittest.TestCase):
    def test_aggregate_includes_all_previews_and_root_files_but_not_git(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, size in [('index.html', 10), ('pr-preview/pr-1/a', 50),
                               ('pr-preview/pr-2/b', 40), ('.git/pack', 500)]:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'x' * size)
            self.assertEqual(budget.check(root, 100), 100)
            with self.assertRaisesRegex(ValueError, 'aggregate'):
                budget.check(root, 99)


if __name__ == '__main__':
    unittest.main()
