"""Technical indicators on price series.

Each indicator returns a float64 NumPy array with the same length as the
input. Positions that have no value yet are ``NaN``.
"""

import numpy as np

from ._array import as_float_array, require_positive_int


def sma(values, window: int) -> np.ndarray:
    """Simple moving average over ``window`` values."""
    values = as_float_array(values)
    window = require_positive_int(window, name="window")
    result = np.full(values.size, np.nan, dtype=np.float64)
    if values.size < window:
        return result
    cumulative = np.cumsum(np.insert(values, 0, 0.0))
    result[window - 1 :] = (cumulative[window:] - cumulative[:-window]) / window
    return result


def ema(values, window: int) -> np.ndarray:
    """Exponential moving average with smoothing factor ``2 / (window + 1)``.

    The first value is the simple average of the first ``window`` values.
    """
    values = as_float_array(values)
    window = require_positive_int(window, name="window")
    result = np.full(values.size, np.nan, dtype=np.float64)
    if values.size < window:
        return result
    alpha = 2.0 / (window + 1.0)
    result[window - 1] = values[:window].mean()
    for index in range(window, values.size):
        result[index] = alpha * values[index] + (1.0 - alpha) * result[index - 1]
    return result


def rsi(values, window: int = 14) -> np.ndarray:
    """Relative Strength Index with Wilder's smoothing.

    Needs ``window + 1`` prices for the first value. A flat series returns 50.
    """
    values = as_float_array(values)
    window = require_positive_int(window, name="window")
    result = np.full(values.size, np.nan, dtype=np.float64)
    if values.size <= window:
        return result

    deltas = np.diff(values)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    average_gain = gains[:window].mean()
    average_loss = losses[:window].mean()
    result[window] = _rsi_value(average_gain, average_loss)
    for index in range(window, deltas.size):
        average_gain = (average_gain * (window - 1) + gains[index]) / window
        average_loss = (average_loss * (window - 1) + losses[index]) / window
        result[index + 1] = _rsi_value(average_gain, average_loss)
    return result


def _rsi_value(average_gain: float, average_loss: float) -> float:
    if average_loss == 0.0 and average_gain == 0.0:
        return 50.0
    if average_loss == 0.0:
        return 100.0
    relative_strength = average_gain / average_loss
    return 100.0 - 100.0 / (1.0 + relative_strength)


def macd(
    values,
    *,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """MACD line, signal line and histogram.

    ``fast`` and ``slow`` are EMA windows, and ``signal`` is the EMA window
    applied to the MACD line. ``fast`` must be less than ``slow``.
    """
    values = as_float_array(values)
    fast = require_positive_int(fast, name="fast")
    slow = require_positive_int(slow, name="slow")
    signal = require_positive_int(signal, name="signal")
    if fast >= slow:
        raise ValueError("fast must be less than slow.")

    macd_line = ema(values, fast) - ema(values, slow)
    signal_line = np.full(values.size, np.nan, dtype=np.float64)
    histogram = np.full(values.size, np.nan, dtype=np.float64)
    valid = ~np.isnan(macd_line)
    if int(valid.sum()) >= signal:
        signal_values = ema(macd_line[valid], signal)
        signal_line[valid] = signal_values
        histogram[valid] = macd_line[valid] - signal_values
    return macd_line, signal_line, histogram


def bollinger_bands(
    values,
    window: int = 20,
    *,
    num_std: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bollinger bands: middle, upper and lower arrays.

    The middle band is the simple moving average. The upper and lower bands
    sit ``num_std`` population standard deviations above and below it.
    """
    values = as_float_array(values)
    window = require_positive_int(window, name="window")
    if not np.isfinite(num_std) or num_std <= 0:
        raise ValueError("num_std must be a finite number greater than zero.")

    middle = sma(values, window)
    upper = np.full(values.size, np.nan, dtype=np.float64)
    lower = np.full(values.size, np.nan, dtype=np.float64)
    if values.size >= window:
        windows = np.lib.stride_tricks.sliding_window_view(values, window)
        standard_deviation = windows.std(axis=1)
        upper[window - 1 :] = middle[window - 1 :] + num_std * standard_deviation
        lower[window - 1 :] = middle[window - 1 :] - num_std * standard_deviation
    return middle, upper, lower
