import numpy as np
from django.test import SimpleTestCase

from apps.analytics.factors import (
    mean_reversion_signal,
    momentum,
    realized_volatility,
    rolling_zscore,
)


class FactorTests(SimpleTestCase):
    def test_momentum(self):
        prices = [100.0, 105.0, 110.0, 120.0]
        self.assertAlmostEqual(momentum(prices, lookback=3), 0.2, places=6)

    def test_realized_volatility_window(self):
        returns = [0.01, -0.02, 0.03, -0.01, 0.02]
        value = realized_volatility(returns, window=3)
        self.assertGreater(value, 0.0)

    def test_rolling_zscore_length(self):
        values = [1.0, 2.0, 3.0, 4.0, 5.0]
        result = rolling_zscore(values, window=3)
        self.assertEqual(result.shape, (5,))
        self.assertTrue(np.isnan(result[0]))
        self.assertTrue(np.isnan(result[1]))
        self.assertFalse(np.isnan(result[2]))

    def test_mean_reversion_signal_sign(self):
        prices = [10.0, 10.0, 10.0, 10.0, 5.0]
        # Price dropped below mean -> positive signal.
        self.assertGreater(mean_reversion_signal(prices, window=4), 0.0)