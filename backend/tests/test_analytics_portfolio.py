import numpy as np
from django.test import SimpleTestCase

from apps.analytics.portfolio import (
    correlation_matrix,
    covariance_matrix,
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