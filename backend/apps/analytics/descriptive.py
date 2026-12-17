"""Descriptive statistics for return series.

Skewness and excess kurtosis use the bias-corrected sample estimators from
SciPy. Values are calculated in ``float64``.
"""

from scipy import stats

from ._array import as_float_array


def mean(values) -> float:
    """Arithmetic mean. Needs at least one value."""
    return float(as_float_array(values, min_size=1).mean())


def std_dev(values, *, ddof: int = 1) -> float:
    """Standard deviation.

    ``ddof`` is 1 by default (sample standard deviation) or 0 (population).
    Needs at least ``ddof + 1`` values.
    """
    if ddof not in (0, 1):
        raise ValueError("ddof must be 0 or 1.")
    return float(as_float_array(values, min_size=ddof + 1).std(ddof=ddof))


def skewness(values) -> float:
    """Bias-corrected sample skewness. Needs at least three values."""
    values = as_float_array(values, min_size=3)
    return float(stats.skew(values, bias=False))


def kurtosis(values) -> float:
    """Bias-corrected sample excess kurtosis (0 for a normal distribution).

    Needs at least four values.
    """
    values = as_float_array(values, min_size=4)
    return float(stats.kurtosis(values, fisher=True, bias=False))


def summary_statistics(values) -> dict[str, float]:
    """Count, mean, std, min, max, skewness and excess kurtosis in one dict.

    Needs at least four values.
    """
    values = as_float_array(values, min_size=4)
    return {
        "count": int(values.size),
        "mean": float(values.mean()),
        "std": float(values.std(ddof=1)),
        "min": float(values.min()),
        "max": float(values.max()),
        "skewness": skewness(values),
        "kurtosis": kurtosis(values),
    }
