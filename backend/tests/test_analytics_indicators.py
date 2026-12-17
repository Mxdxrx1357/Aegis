"""Tests for the analytics technical indicators."""

import math
import unittest

import numpy as np

from apps.analytics.indicators import bollinger_bands, ema, macd, rsi, sma


class MovingAverageTests(unittest.TestCase):
    def test_sma_has_nan_before_first_full_window(self):
        result = sma([1.0, 2.0, 3.0, 4.0, 5.0], 3)

        self.assertTrue(np.isnan(result[:2]).all())
        np.testing.assert_allclose(result[2:], [2.0, 3.0, 4.0])

    def test_sma_returns_all_nan_when_series_is_too_short(self):
        result = sma([1.0, 2.0], 3)

        self.assertTrue(np.isnan(result).all())

    def test_ema_seeds_with_sma_and_smooths_after(self):
        # window 3: alpha = 0.5. Seed at index 2 = mean(1, 2, 3) = 2.
        # Index 3 = 0.5 * 4 + 0.5 * 2 = 3. Index 4 = 0.5 * 5 + 0.5 * 3 = 4.
        result = ema([1.0, 2.0, 3.0, 4.0, 5.0], 3)

        self.assertTrue(np.isnan(result[:2]).all())
        np.testing.assert_allclose(result[2:], [2.0, 3.0, 4.0])

    def test_invalid_window_raises(self):
        with self.assertRaises(ValueError):
            sma([1.0, 2.0], 0)
        with self.assertRaises(ValueError):
            ema([1.0, 2.0], 1.5)
        with self.assertRaises(ValueError):
            sma([1.0, 2.0], True)


class RsiTests(unittest.TestCase):
    def test_rsi_matches_hand_calculation(self):
        # window 2 over prices [10, 11, 10, 12]:
        # deltas +1, -1, +2. First averages: gain 0.5, loss 0.5 -> RSI 50.
        # Next delta +2: gain (0.5 * 1 + 2) / 2 = 1.25, loss 0.25 -> RSI 83.333...
        result = rsi([10.0, 11.0, 10.0, 12.0], window=2)

        self.assertTrue(np.isnan(result[:2]).all())
        self.assertAlmostEqual(result[2], 50.0)
        self.assertAlmostEqual(result[3], 100.0 - 100.0 / 6.0)

    def test_all_gains_give_rsi_100(self):
        result = rsi([float(value) for value in range(1, 16)], window=14)

        self.assertTrue(np.isnan(result[:14]).all())
        self.assertEqual(result[14], 100.0)

    def test_all_losses_give_rsi_0(self):
        result = rsi([float(value) for value in range(15, 0, -1)], window=14)

        self.assertEqual(result[14], 0.0)

    def test_flat_series_gives_rsi_50(self):
        result = rsi([5.0] * 16, window=14)

        self.assertEqual(result[14], 50.0)

    def test_series_too_short_gives_all_nan(self):
        result = rsi([1.0, 2.0, 3.0], window=14)

        self.assertTrue(np.isnan(result).all())


class MacdTests(unittest.TestCase):
    def test_constant_series_has_zero_macd_after_start(self):
        result = macd([5.0] * 30, fast=2, slow=4, signal=2)
        macd_line, signal_line, histogram = result

        self.assertTrue(np.isnan(macd_line[:3]).all())
        np.testing.assert_allclose(macd_line[3:], 0.0, atol=1e-12)
        self.assertTrue(np.isnan(signal_line[:4]).all())
        np.testing.assert_allclose(signal_line[4:], 0.0, atol=1e-12)
        self.assertTrue(np.isnan(histogram[:4]).all())
        np.testing.assert_allclose(histogram[4:], 0.0, atol=1e-12)

    def test_short_series_has_no_signal_line(self):
        macd_line, signal_line, histogram = macd([1.0, 2.0, 3.0], fast=2, slow=3, signal=2)

        self.assertTrue(np.isnan(signal_line).all())
        self.assertTrue(np.isnan(histogram).all())

    def test_fast_must_be_less_than_slow(self):
        with self.assertRaises(ValueError):
            macd([1.0, 2.0, 3.0], fast=3, slow=3, signal=1)


class BollingerBandsTests(unittest.TestCase):
    def test_bands_use_population_standard_deviation(self):
        middle, upper, lower = bollinger_bands([1.0, 2.0, 3.0, 4.0, 5.0], 3, num_std=2.0)
        deviation = math.sqrt(2 / 3)

        self.assertTrue(np.isnan(middle[:2]).all())
        self.assertTrue(np.isnan(upper[:2]).all())
        self.assertTrue(np.isnan(lower[:2]).all())
        np.testing.assert_allclose(middle[2:], [2.0, 3.0, 4.0])
        self.assertAlmostEqual(upper[2], 2.0 + 2.0 * deviation, places=12)
        self.assertAlmostEqual(lower[2], 2.0 - 2.0 * deviation, places=12)

    def test_invalid_parameters_raise(self):
        with self.assertRaises(ValueError):
            bollinger_bands([1.0, 2.0], 2, num_std=0.0)
        with self.assertRaises(ValueError):
            bollinger_bands([1.0, 2.0], 0)
