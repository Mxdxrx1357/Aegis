"""Simple market regime classification helpers.

Pure functions with no database access.
"""

import numpy as np

from ._array import as_float_array, require_positive_int
from .factors import realized_volatility


def trend_strength(prices) -> float:
    """Linear-regression slope of prices divided by their mean.

    Positive means an uptrend, negative a downtrend.
    """
    prices = as_float_array(prices, min_size=2)
    x = np.arange(prices.size, dtype=np.float64)
    slope = np.polyfit(x, prices, 1)[0]
    mean_price = prices.mean()
    if mean_price == 0.0:
        return 0.0
    return float(slope / mean_price)


def autocorrelation(returns, lag: int = 1) -> float:
    """Pearson autocorrelation of returns at ``lag``."""
    returns = as_float_array(returns, min_size=2)
    lag = require_positive_int(lag, name="lag")
    if returns.size <= lag:
        raise ValueError("returns needs more values than the lag.")
    left = returns[:-lag] if lag else returns
    right = returns[lag:]
    if left.std(ddof=0) == 0.0 or right.std(ddof=0) == 0.0:
        return 0.0
    return float(np.corrcoef(left, right)[0, 1])


def classify_regime(prices, *, volatility_window: int = 20) -> str:
    """Classify the price series as 'trending' or 'mean_reverting'.

    Uses trend strength and first-order autocorrelation of returns. A strong
    linear trend or positive autocorrelation yields 'trending'; negative
    autocorrelation yields 'mean_reverting'. Otherwise 'neutral'.
    """
    prices = as_float_array(prices, min_size=3)
    ts = trend_strength(prices)
    returns = np.diff(prices) / prices[:-1]
    ac = autocorrelation(returns, lag=1)
    if abs(ts) > 0.001 or ac > 0.1:
        return "trending"
    if ac < -0.1:
        return "mean_reverting"
    return "neutral"