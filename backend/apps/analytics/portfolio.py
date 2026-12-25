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