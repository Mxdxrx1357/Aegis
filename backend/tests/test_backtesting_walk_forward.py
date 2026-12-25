from django.test import SimpleTestCase

from apps.backtesting.walk_forward import purged_cv_splits, walk_forward_splits


class WalkForwardTests(SimpleTestCase):
    def test_walk_forward_basic(self):
        folds = walk_forward_splits(10, train_size=4, test_size=2)
        self.assertEqual(len(folds), 3)
        self.assertEqual(folds[0][0], [0, 1, 2, 3])
        self.assertEqual(folds[0][1], [4, 5])

    def test_walk_forward_step(self):
        folds = walk_forward_splits(12, train_size=4, test_size=2, step=1)
        self.assertGreater(len(folds), 2)

    def test_walk_forward_too_small(self):
        self.assertEqual(walk_forward_splits(5, train_size=4, test_size=2), [])

    def test_purged_cv_count(self):
        folds = purged_cv_splits(10, n_splits=3, purge_gap=1, embargo=1)
        self.assertEqual(len(folds), 3)

    def test_purged_cv_excludes_test(self):
        folds = purged_cv_splits(6, n_splits=2)
        for train, test in folds:
            self.assertTrue(set(train).isdisjoint(set(test)))

    def test_purged_cv_rejects_bad_splits(self):
        with self.assertRaises(ValueError):
            purged_cv_splits(10, n_splits=1)