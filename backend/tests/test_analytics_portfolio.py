import numpy as np
from django.test import SimpleTestCase

from apps.analytics.portfolio import (
    correlation_matrix,
    covariance_matrix,
    mean_returns,
    mean_variance_weights,
    portfolio_variance,
)


class PortfolioAnalyticsTests(SimpleTestCase):
    def setUp(self):
        self.prices = [
            [100.0, 101.0, 102.0, 103.0, 104.0],
            [50.0, 51.0, 49.0, 52.0, 50.0],
        ]

    def test_covariance_shape(self):
        cov = covariance_matrix(self.prices)
        self.assertEqual(cov.shape, (2, 2))

    def test_correlation_diagonal_one(self):
        corr = correlation_matrix(self.prices)
        self.assertAlmostEqual(corr[0, 0], 1.0, places=6)
        self.assertAlmostEqual(corr[1, 1], 1.0, places=6)

    def test_portfolio_variance_positive(self):
        var = portfolio_variance([0.5, 0.5], self.prices)
        self.assertGreaterEqual(var, 0.0)

    def test_mismatched_lengths_raise(self):
        with self.assertRaises(ValueError):
            covariance_matrix([[1.0, 2.0], [1.0, 2.0, 3.0]])


class MeanVarianceOptimizerTests(SimpleTestCase):
    def setUp(self):
        self.prices = [
            [100.0, 102.0, 104.0, 107.0, 110.0, 113.0],
            [50.0, 49.0, 50.0, 48.0, 49.0, 47.0],
        ]

    def test_weights_sum_to_one_and_are_long_only(self):
        weights = mean_variance_weights(self.prices)
        self.assertAlmostEqual(float(weights.sum()), 1.0, places=6)
        self.assertTrue((weights >= -1e-9).all())

    def test_max_weight_is_respected(self):
        weights = mean_variance_weights(self.prices, max_weight=0.6)
        self.assertAlmostEqual(float(weights.sum()), 1.0, places=6)
        self.assertTrue((weights <= 0.6 + 1e-6).all())

    def test_mean_returns_shape(self):
        self.assertEqual(mean_returns(self.prices).shape, (2,))

    def test_infeasible_max_weight_raises(self):
        with self.assertRaises(ValueError):
            mean_variance_weights(self.prices, max_weight=0.4)
