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


    def test_plans_oldest_evictions_without_touching_the_new_preview_or_host(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidates = [f'pr-preview/pr-{number}' for number in (5, 4, 3, 2, 1)]
            current = 'pr-preview/pr-6'
            (root / 'index.html').write_bytes(b'x' * 20)
            for folder in candidates + [current]:
                item = root / folder / 'index.html'
                item.parent.mkdir(parents=True)
                # Sparse files still count toward the published bytes limit.
                with item.open('wb') as stream:
                    stream.truncate(150_000_000)
            self.assertEqual(budget.plan_evictions(root, 800_000_000, current, candidates), [candidates[-1]])
            self.assertEqual(budget.plan_evictions(root, 600_000_000, current, candidates), [candidates[-1], candidates[-2], candidates[-3]])
            with self.assertRaisesRegex(ValueError, 'host files'):
                budget.plan_evictions(root, 150_000_000, current, candidates)
            self.assertTrue((root / current / 'index.html').is_file())
            self.assertTrue((root / candidates[-1] / 'index.html').is_file())


if __name__ == '__main__':
    unittest.main()
