"""Return and growth calculations on price and return series.

Empty input returns an empty array, except where noted.
"""

import numpy as np

from ._array import as_float_array


def _price_ratios(prices) -> np.ndarray:
    """Return ``p[t] / p[t-1]`` for a positive price series."""
    prices = as_float_array(prices, name="prices")
    if prices.size == 0:
        return np.array([], dtype=np.float64)
    if np.any(prices <= 0):
        raise ValueError("prices must be greater than zero.")
    return prices[1:] / prices[:-1]


def simple_returns(prices) -> np.ndarray:
    """Period-over-period returns ``p[t] / p[t-1] - 1``.

    Prices must be greater than zero. One price or no prices gives an empty
    array.
    """
    return _price_ratios(prices) - 1.0


def log_returns(prices) -> np.ndarray:
    """Continuously compounded returns ``ln(p[t] / p[t-1])``.

    Prices must be greater than zero. One price or no prices gives an empty
    array.
    """
    return np.log(_price_ratios(prices))


def cumulative_returns(returns) -> np.ndarray:
    """Growth of 1 unit compounded from a series of simple returns."""
    returns = as_float_array(returns, name="returns")
    return np.cumprod(1.0 + returns) - 1.0


def equity_curve(returns, *, initial: float = 1.0) -> np.ndarray:
    """Equity value after each return, starting from ``initial``."""
    if not np.isfinite(initial) or initial <= 0:
        raise ValueError("initial must be a finite number greater than zero.")
    returns = as_float_array(returns, name="returns")
    return float(initial) * np.cumprod(1.0 + returns)
