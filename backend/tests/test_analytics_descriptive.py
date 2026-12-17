"""Tests for the analytics descriptive statistics."""

import math
import unittest

from apps.analytics.descriptive import (
    kurtosis,
    mean,
    skewness,
    std_dev,
    summary_statistics,
)


class DescriptiveStatisticsTests(unittest.TestCase):
    def test_mean_and_standard_deviation(self):
        self.assertAlmostEqual(mean([1.0, 2.0, 3.0]), 2.0)
        self.assertAlmostEqual(std_dev([1.0, 2.0, 3.0]), 1.0)
        self.assertAlmostEqual(std_dev([1.0, 2.0, 3.0], ddof=0), math.sqrt(2 / 3))

    def test_skewness(self):
        self.assertAlmostEqual(skewness([1.0, 2.0, 3.0]), 0.0)
        self.assertGreater(skewness([1.0, 2.0, 10.0]), 0.0)

    def test_excess_kurtosis(self):
        self.assertAlmostEqual(kurtosis([1.0, 2.0, 3.0, 4.0]), -1.2, places=10)

    def test_summary_statistics(self):
        summary = summary_statistics([1.0, 2.0, 3.0, 4.0])

        self.assertEqual(summary["count"], 4)
        self.assertAlmostEqual(summary["mean"], 2.5)
        self.assertAlmostEqual(summary["std"], math.sqrt(5 / 3))
        self.assertEqual(summary["min"], 1.0)
        self.assertEqual(summary["max"], 4.0)
        self.assertAlmostEqual(summary["skewness"], 0.0)
        self.assertAlmostEqual(summary["kurtosis"], -1.2, places=10)

    def test_too_few_values_raise(self):
        with self.assertRaises(ValueError):
            mean([])
        with self.assertRaises(ValueError):
            std_dev([1.0])
        with self.assertRaises(ValueError):
            skewness([1.0, 2.0])
        with self.assertRaises(ValueError):
            kurtosis([1.0, 2.0, 3.0])
        with self.assertRaises(ValueError):
            summary_statistics([1.0, 2.0, 3.0])

    def test_invalid_input_raises(self):
        with self.assertRaises(ValueError):
            mean([1.0, float("nan")])
        with self.assertRaises(ValueError):
            std_dev([1.0, 2.0], ddof=2)
