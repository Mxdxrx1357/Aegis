"""Research factor helpers for price and return series.

Pure functions with no database access. Inputs are converted to float64.
"""

import numpy as np

from ._array import as_float_array, require_positive_int


def momentum(prices, lookback: int = 20) -> float:
    """Price momentum over ``lookback`` bars: last / first - 1.

    Needs at least ``lookback + 1`` prices.
    """
    prices = as_float_array(prices, min_size=2)
    lookback = require_positive_int(lookback, name="lookback")
    if prices.size < lookback + 1:
        raise ValueError(
            f"prices needs at least {lookback + 1} values for lookback {lookback}."
        )
    return float(prices[-1] / prices[-lookback - 1] - 1.0)


def realized_volatility(returns, window: int | None = None) -> float:
    """Sample standard deviation of returns.

    When ``window`` is given, only the last ``window`` returns are used.
    """
    returns = as_float_array(returns, min_size=2)
    if window is not None:
        window = require_positive_int(window, name="window")
        returns = returns[-window:]
        if returns.size < 2:
            raise ValueError("window needs at least 2 returns.")
    return float(np.std(returns, ddof=1))


def rolling_zscore(values, window: int) -> np.ndarray:
    """Rolling z-score of the last value in each window.

    Returns an array of the same length as ``values``; positions before the
    first full window are ``NaN``.
    """
    values = as_float_array(values)
    window = require_positive_int(window, name="window")
    result = np.full(values.size, np.nan, dtype=np.float64)
    if values.size < window:
        return result
    for index in range(window - 1, values.size):
        chunk = values[index - window + 1 : index + 1]
        mean = chunk.mean()
        std = chunk.std(ddof=1)
        if std == 0.0:
            result[index] = 0.0
        else:
            result[index] = (values[index] - mean) / std
    return result


def mean_reversion_signal(prices, window: int = 20) -> float:
    """Negative of the rolling z-score of the latest price.

    A positive value suggests the price is below its recent mean.
    """
    z = rolling_zscore(prices, window)
    last = z[-1]
    if np.isnan(last):
        raise ValueError("Not enough prices for the requested window.")
    return float(-last)