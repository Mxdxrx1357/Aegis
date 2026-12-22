"""Tests for the analytics risk and performance metrics."""

import math
import unittest

import numpy as np

from apps.analytics.risk import (
    annualized_return,
    annualized_volatility,
    calmar_ratio,
    conditional_value_at_risk,
    drawdown_series,
    normalise_weights,
    rebalance_deltas,
    max_drawdown,
    sharpe_ratio,
    sortino_ratio,
    stress_equity,
    value_at_risk,
)


class DrawdownTests(unittest.TestCase):
    def test_drawdown_series_from_running_peak(self):
        result = drawdown_series([100.0, 120.0, 90.0, 110.0, 60.0])

        np.testing.assert_allclose(result, [0.0, 0.0, -0.25, 110.0 / 120.0 - 1.0, -0.5])

    def test_max_drawdown_is_positive_fraction(self):
        self.assertAlmostEqual(max_drawdown([100.0, 120.0, 90.0, 110.0, 60.0]), 0.5)

    def test_rising_equity_has_zero_drawdown(self):
        self.assertEqual(max_drawdown([100.0, 110.0, 120.0]), 0.0)

    def test_non_positive_equity_raises(self):
        with self.assertRaises(ValueError):
            drawdown_series([100.0, 0.0])
        with self.assertRaises(ValueError):
            max_drawdown([])


class AnnualizedMetricTests(unittest.TestCase):
    def test_annualized_return_compounds(self):
        self.assertAlmostEqual(annualized_return([0.1, -0.1], periods_per_year=2), -0.01)

    def test_annualized_return_rejects_total_loss_or_worse(self):
        with self.assertRaises(ValueError):
            annualized_return([-1.0], periods_per_year=1)
        with self.assertRaises(ValueError):
            annualized_return([0.1], periods_per_year=0)

    def test_annualized_volatility(self):
        returns = [0.01, -0.01, 0.02, -0.02]
        # Sample variance = (1e-4 + 1e-4 + 4e-4 + 4e-4) / 3 = 1e-3 / 3.
        expected = math.sqrt(1e-3 / 3) * math.sqrt(252)

        self.assertAlmostEqual(annualized_volatility(returns, periods_per_year=252), expected)

    def test_sharpe_ratio(self):
        # mean 0.02, sample std 0.01, 12 periods per year.
        self.assertAlmostEqual(
            sharpe_ratio([0.01, 0.02, 0.03], periods_per_year=12),
            2.0 * math.sqrt(12),
            places=12,
        )

    def test_sharpe_ratio_subtracts_risk_free_rate(self):
        # Annual 0.12 over 12 periods = 0.01 per period.
        # Excess returns [0.0, 0.01, 0.02]: mean 0.01, sample std 0.01.
        self.assertAlmostEqual(
            sharpe_ratio([0.01, 0.02, 0.03], periods_per_year=12, risk_free_rate=0.12),
            math.sqrt(12),
            places=12,
        )

    def test_sharpe_ratio_is_nan_for_zero_volatility(self):
        self.assertTrue(math.isnan(sharpe_ratio([0.01, 0.01, 0.01], periods_per_year=12)))

    def test_sortino_ratio(self):
        # mean 0.005. Downside squares: 1e-4 and 4e-4, over all 4 periods.
        # Downside deviation = sqrt(1.25e-4). Ratio = 0.005 / sqrt(1.25e-4) = 1/sqrt(5).
        result = sortino_ratio([0.02, -0.01, 0.03, -0.02], periods_per_year=1)

        self.assertAlmostEqual(result, 1.0 / math.sqrt(5), places=12)

    def test_sortino_ratio_is_nan_without_downside(self):
        self.assertTrue(math.isnan(sortino_ratio([0.01, 0.02], periods_per_year=12)))

    def test_calmar_ratio_uses_initial_equity_point(self):
        # Equity path: 1.0 -> 1.1 -> 0.88 -> 0.968. Max drawdown = 0.2.
        # Annualised return over 3 periods = 0.968 ** (1/3) - 1.
        returns = [0.1, -0.2, 0.1]
        expected = (0.968 ** (1 / 3) - 1.0) / 0.2

        self.assertAlmostEqual(calmar_ratio(returns, periods_per_year=1), expected, places=12)

    def test_calmar_ratio_is_nan_without_drawdown(self):
        self.assertTrue(math.isnan(calmar_ratio([0.01, 0.02], periods_per_year=12)))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            sharpe_ratio([0.01, 0.02], periods_per_year=12, risk_free_rate=float("nan"))
        with self.assertRaises(ValueError):
            annualized_volatility([0.01], periods_per_year=12)
        with self.assertRaises(ValueError):
            sortino_ratio([], periods_per_year=12)


class PortfolioRiskTests(unittest.TestCase):
    def test_value_at_risk_returns_positive_loss(self):
        returns = [-0.05, -0.02, 0.01, 0.03, 0.04]
        var = value_at_risk(returns, confidence=0.95)

        self.assertGreater(var, 0)

    def test_conditional_value_at_risk_is_at_least_var(self):
        returns = [-0.10, -0.05, -0.02, 0.01, 0.03]
        var = value_at_risk(returns, confidence=0.95)
        cvar = conditional_value_at_risk(returns, confidence=0.95)

        self.assertGreaterEqual(cvar, var)

    def test_stress_equity_applies_shock(self):
        result = stress_equity([100.0, 200.0], shock=-0.2)

        np.testing.assert_allclose(result, [80.0, 160.0])

    def test_invalid_confidence_raises(self):
        with self.assertRaises(ValueError):
            value_at_risk([0.01, 0.02], confidence=1.0)
        with self.assertRaises(ValueError):
            conditional_value_at_risk([0.01, 0.02], confidence=0.0)


class RebalancingTests(unittest.TestCase):
    def test_normalise_weights_sums_to_one(self):
        result = normalise_weights([1.0, 2.0, 1.0])

        np.testing.assert_allclose(result, [0.25, 0.5, 0.25])

    def test_rebalance_deltas_returns_difference(self):
        result = rebalance_deltas([1.0, 2.0], [1.5, 1.5])

        np.testing.assert_allclose(result, [0.5, -0.5])

    def test_invalid_weights_raise(self):
        with self.assertRaises(ValueError):
            normalise_weights([0.0, 0.0])
        with self.assertRaises(ValueError):
            normalise_weights([-1.0, 2.0])
        with self.assertRaises(ValueError):
            rebalance_deltas([1.0], [1.0, 2.0])
