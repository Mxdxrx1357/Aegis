"""Risk and performance metrics for return and equity series.

Annualised metrics need an explicit ``periods_per_year`` because markets
differ: 252 trading days for equities, 365 days for crypto.
"""

import numpy as np

from ._array import as_float_array, require_positive_int


def drawdown_series(equity) -> np.ndarray:
    """Fractional drop from the running peak for each equity value.

    Values are zero or negative. Equity values must be greater than zero.
    """
    equity = as_float_array(equity, name="equity", min_size=1)
    if np.any(equity <= 0):
        raise ValueError("equity values must be greater than zero.")
    peaks = np.maximum.accumulate(equity)
    return equity / peaks - 1.0


def max_drawdown(equity) -> float:
    """Largest peak-to-trough drop, as a positive fraction of the peak.

    Returns 0.0 when equity never falls below its running peak.
    """
    return float(-drawdown_series(equity).min())


def annualized_return(returns, *, periods_per_year: int) -> float:
    """Geometric annualised return. Needs at least one return greater than -1."""
    periods_per_year = require_positive_int(periods_per_year, name="periods_per_year")
    returns = as_float_array(returns, name="returns", min_size=1)
    if np.any(returns <= -1):
        raise ValueError("returns must be greater than -1.")
    growth = float(np.prod(1.0 + returns))
    return growth ** (periods_per_year / returns.size) - 1.0


def annualized_volatility(returns, *, periods_per_year: int) -> float:
    """Sample standard deviation of returns times sqrt(periods_per_year)."""
    periods_per_year = require_positive_int(periods_per_year, name="periods_per_year")
    returns = as_float_array(returns, name="returns", min_size=2)
    return float(np.std(returns, ddof=1) * np.sqrt(periods_per_year))


def sharpe_ratio(
    returns,
    *,
    periods_per_year: int,
    risk_free_rate: float = 0.0,
) -> float:
    """Annualised excess return per unit of total volatility.

    ``risk_free_rate`` is an annual rate. Returns NaN when volatility is zero.
    """
    periods_per_year = require_positive_int(periods_per_year, name="periods_per_year")
    returns = as_float_array(returns, name="returns", min_size=2)
    excess = _excess_returns(returns, risk_free_rate, periods_per_year)
    standard_deviation = float(np.std(excess, ddof=1))
    if standard_deviation == 0.0:
        return float("nan")
    return float(np.mean(excess) / standard_deviation * np.sqrt(periods_per_year))


def sortino_ratio(
    returns,
    *,
    periods_per_year: int,
    risk_free_rate: float = 0.0,
) -> float:
    """Annualised excess return per unit of downside deviation.

    Downside deviation uses all periods in the denominator. Returns NaN when
    there are no returns below the target.
    """
    periods_per_year = require_positive_int(periods_per_year, name="periods_per_year")
    returns = as_float_array(returns, name="returns", min_size=1)
    excess = _excess_returns(returns, risk_free_rate, periods_per_year)
    downside = np.minimum(excess, 0.0)
    downside_deviation = float(np.sqrt(np.mean(downside**2)))
    if downside_deviation == 0.0:
        return float("nan")
    return float(np.mean(excess) / downside_deviation * np.sqrt(periods_per_year))


def calmar_ratio(returns, *, periods_per_year: int) -> float:
    """Annualised return divided by the max drawdown from the initial value.

    The equity path starts at 1.0 before the first return. Returns NaN when
    equity never falls below its running peak.
    """
    periods_per_year = require_positive_int(periods_per_year, name="periods_per_year")
    returns = as_float_array(returns, name="returns", min_size=1)
    if np.any(returns <= -1):
        raise ValueError("returns must be greater than -1.")
    growth = np.cumprod(1.0 + returns)
    drawdown = max_drawdown(np.concatenate(([1.0], growth)))
    if drawdown == 0.0:
        return float("nan")
    annualized = float(growth[-1]) ** (periods_per_year / returns.size) - 1.0
    return annualized / drawdown


def value_at_risk(returns, *, confidence: float = 0.95) -> float:
    """Historical Value at Risk for a return series.

    Returns a positive loss fraction at the requested confidence level.
    """
    if not np.isfinite(confidence) or confidence <= 0 or confidence >= 1:
        raise ValueError("confidence must be between 0 and 1.")
    returns = as_float_array(returns, name="returns", min_size=1)
    return float(-np.quantile(returns, 1.0 - confidence))


def conditional_value_at_risk(returns, *, confidence: float = 0.95) -> float:
    """Average loss in the tail beyond Value at Risk."""
    if not np.isfinite(confidence) or confidence <= 0 or confidence >= 1:
        raise ValueError("confidence must be between 0 and 1.")
    returns = as_float_array(returns, name="returns", min_size=1)
    var = value_at_risk(returns, confidence=confidence)
    tail = returns[returns <= -var]
    if tail.size == 0:
        return var
    return float(-np.mean(tail))


def normalise_weights(weights) -> np.ndarray:
    """Return weights scaled so they sum to one."""
    weights = as_float_array(weights, name="weights", min_size=1)
    if np.any(weights < 0):
        raise ValueError("weights cannot be negative.")
    total = float(np.sum(weights))
    if total <= 0:
        raise ValueError("weights must sum to more than zero.")
    return weights / total


def rebalance_deltas(
    current_quantities, target_quantities
) -> np.ndarray:
    """Return the quantity change needed to reach target weights."""
    current = as_float_array(current_quantities, name="current_quantities", min_size=1)
    target = as_float_array(target_quantities, name="target_quantities", min_size=1)
    if current.size != target.size:
        raise ValueError("current and target must have the same length.")
    return target - current


def stress_equity(equity, *, shock: float) -> np.ndarray:
    """Apply a one-off shock to an equity series.

    A shock of -0.20 reduces every equity value by 20 percent.
    """
    if not np.isfinite(shock):
        raise ValueError("shock must be finite.")
    equity = as_float_array(equity, name="equity", min_size=1)
    if np.any(equity <= 0):
        raise ValueError("equity values must be greater than zero.")
    return equity * (1.0 + shock)


def _excess_returns(
    returns: np.ndarray, risk_free_rate: float, periods_per_year: int
) -> np.ndarray:
    if not np.isfinite(risk_free_rate):
        raise ValueError("risk_free_rate must be finite.")
    return returns - risk_free_rate / periods_per_year
