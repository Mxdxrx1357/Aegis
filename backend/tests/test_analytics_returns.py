"""Tests for the analytics return functions."""

import math
import unittest

import numpy as np
import pandas as pd

from apps.analytics.returns import (
    cumulative_returns,
    equity_curve,
    log_returns,
    simple_returns,
)


class SimpleReturnsTests(unittest.TestCase):
    def test_simple_returns_from_prices(self):
        result = simple_returns([100.0, 110.0, 99.0])

        np.testing.assert_allclose(result, [0.1, -0.1], atol=1e-12)

    def test_accepts_numpy_arrays_and_pandas_series(self):
        prices = np.array([50.0, 55.0])

        np.testing.assert_allclose(simple_returns(prices), [0.1])
        np.testing.assert_allclose(simple_returns(pd.Series(prices)), [0.1])

    def test_empty_or_single_price_gives_empty_array(self):
        self.assertEqual(simple_returns([]).size, 0)
        self.assertEqual(simple_returns([100.0]).size, 0)

    def test_non_positive_price_raises(self):
        with self.assertRaises(ValueError):
            simple_returns([100.0, 0.0])
        with self.assertRaises(ValueError):
            simple_returns([-5.0, 10.0])

    def test_nan_price_raises(self):
        with self.assertRaises(ValueError):
            simple_returns([100.0, float("nan")])

    def test_two_dimensional_input_raises(self):
        with self.assertRaises(ValueError):
            simple_returns([[100.0, 110.0]])


class LogReturnsTests(unittest.TestCase):
    def test_log_returns_from_prices(self):
        result = log_returns([100.0, 110.0, 99.0])

        np.testing.assert_allclose(result, [math.log(1.1), math.log(0.9)], atol=1e-12)

    def test_non_positive_price_raises(self):
        with self.assertRaises(ValueError):
            log_returns([100.0, -1.0])


class GrowthTests(unittest.TestCase):
    def test_cumulative_returns_compound(self):
        result = cumulative_returns([0.1, -0.1])

        np.testing.assert_allclose(result, [0.1, -0.01], atol=1e-12)

    def test_equity_curve_starts_from_initial_value(self):
        result = equity_curve([0.1, -0.1], initial=100.0)

        np.testing.assert_allclose(result, [110.0, 99.0], atol=1e-12)

    def test_equity_curve_rejects_bad_initial_value(self):
        with self.assertRaises(ValueError):
            equity_curve([0.1], initial=0.0)
        with self.assertRaises(ValueError):
            equity_curve([0.1], initial=float("nan"))

    def test_empty_returns_give_empty_arrays(self):
        self.assertEqual(cumulative_returns([]).size, 0)
        self.assertEqual(equity_curve([]).size, 0)
