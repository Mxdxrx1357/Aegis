"""Pure Python quantitative analytics engine.

This package has no Django models and no database access. It takes lists,
NumPy arrays or pandas Series of numbers and returns numbers or float64 NumPy
arrays. Inputs are converted to ``float64`` for calculation; stored prices,
money and quantities stay ``Decimal`` outside this package.
"""
