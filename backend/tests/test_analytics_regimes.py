from django.test import SimpleTestCase

from apps.analytics.regimes import autocorrelation, classify_regime, trend_strength


class RegimeTests(SimpleTestCase):
    def test_trend_strength_uptrend(self):
        prices = [10.0, 11.0, 12.0, 13.0, 14.0]
        self.assertGreater(trend_strength(prices), 0.0)

    def test_autocorrelation_range(self):
        returns = [0.01, 0.02, 0.01, 0.02, 0.01, 0.02]
        value = autocorrelation(returns, lag=1)
        self.assertGreaterEqual(value, -1.0)
        self.assertLessEqual(value, 1.0)

    def test_classify_trending(self):
        prices = [10.0 + i for i in range(30)]
        self.assertEqual(classify_regime(prices), "trending")

    def test_classify_mean_reverting(self):
        prices = [10.0, 12.0, 9.0, 11.0, 8.0, 12.0, 9.0, 11.0]
        # Just ensure it returns a valid label.
        self.assertIn(classify_regime(prices), {"trending", "mean_reverting", "neutral"})