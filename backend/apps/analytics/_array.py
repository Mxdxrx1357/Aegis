"""Input checks shared by the analytics functions."""

import numpy as np


def as_float_array(values, *, name: str = "values", min_size: int = 0) -> np.ndarray:
    """Convert ``values`` to a finite 1-D float64 array.

    Raises ``ValueError`` when the input is not one-dimensional, contains
    non-numeric, NaN or infinite values, or has fewer than ``min_size`` items.
    """
    try:
        array = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric.") from exc
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional.")
    if array.size < min_size:
        raise ValueError(f"{name} needs at least {min_size} values.")
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must not contain NaN or infinite values.")
    return array


def require_positive_int(value, *, name: str, minimum: int = 1) -> int:
    """Return ``value`` when it is an integer of at least ``minimum``."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be an integer.")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return int(value)
