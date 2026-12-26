"""Multi-asset portfolio construction helpers.

Pure functions with no database access. Inputs are converted to float64.
"""

import numpy as np

from ._array import as_float_array


def returns_matrix(prices) -> np.ndarray:
    """Convert a list of price series into a (n_assets, n_returns) matrix.

    ``prices`` is a sequence of price series (one per asset). All series must
    have the same length and at least 2 values.
    """
    arrays = [as_float_array(series, min_size=2) for series in prices]
    lengths = {arr.size for arr in arrays}
    if len(lengths) != 1:
        raise ValueError("All price series must have the same length.")
    matrix = np.vstack([np.diff(arr) / arr[:-1] for arr in arrays])
    return matrix


def covariance_matrix(prices) -> np.ndarray:
    """Sample covariance matrix of asset returns."""
    matrix = returns_matrix(prices)
    return np.cov(matrix, rowvar=True, ddof=1)


def correlation_matrix(prices) -> np.ndarray:
    """Correlation matrix of asset returns."""
    matrix = returns_matrix(prices)
    return np.corrcoef(matrix, rowvar=True)


def portfolio_variance(weights, prices) -> float:
    """Portfolio variance given weights and price series."""
    weights = as_float_array(weights)
    cov = covariance_matrix(prices)
    if weights.size != cov.shape[0]:
        raise ValueError("weights length must match number of assets.")
    return float(weights @ cov @ weights)

def mean_returns(prices) -> np.ndarray:
    """Mean return of each asset's price series."""
    return returns_matrix(prices).mean(axis=1)


def mean_variance_weights(
    prices,
    *,
    risk_aversion: float = 1.0,
    max_weight: float | None = None,
    min_weight: float = 0.0,
    allow_short: bool = False,
    expected_returns=None,
) -> np.ndarray:
    """Long-only (by default) mean-variance optimal weights.

    Maximises ``w^T mu - risk_aversion / 2 * w^T Sigma w`` subject to weights
    summing to one and falling between ``min_weight`` and ``max_weight``.
    Returns weights in the same order as ``prices``.
    """
    if not np.isfinite(risk_aversion) or risk_aversion <= 0:
        raise ValueError("risk_aversion must be a positive finite number.")
    if min_weight < 0 and not allow_short:
        raise ValueError("min_weight cannot be negative unless short selling is allowed.")
    if max_weight is not None and (not np.isfinite(max_weight) or max_weight <= 0):
        raise ValueError("max_weight must be greater than zero.")
    if expected_returns is not None:
        mu = as_float_array(expected_returns, name="expected_returns", min_size=1)
    else:
        mu = mean_returns(prices)
    cov = covariance_matrix(prices)
    n = mu.size
    if cov.shape != (n, n):
        raise ValueError("expected_returns length must match number of assets.")
    if max_weight is not None and max_weight * n < 1.0 - 1e-9:
        raise ValueError("max_weight is too small for the weights to sum to one.")
    if allow_short:
        bounds = [(-1.0, 1.0)] * n
    else:
        upper = 1.0 if max_weight is None else float(max_weight)
        bounds = [(max(0.0, float(min_weight)), upper)] * n

    def objective(w):
        return -(mu @ w - 0.5 * risk_aversion * (w @ cov @ w))

    x0 = np.full(n, 1.0 / n)
    constraints = [{"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)}]
    from scipy.optimize import minimize

    result = minimize(
        objective,
        x0,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
    )
    if not result.success or not np.all(np.isfinite(result.x)):
        raise ValueError("Mean-variance optimisation did not converge.")
    weights = np.asarray(result.x, dtype=float)
    total = float(weights.sum())
    if abs(total) < 1e-12:
        raise ValueError("Mean-variance optimisation returned zero weights.")
    return weights / total
