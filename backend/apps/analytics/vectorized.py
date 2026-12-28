"""Vectorized research engine for target-position signals.

This is the fast research model: it applies the documented execution rules
(ADR 0013, ADR 0053) in float64 NumPy and can evaluate many parameter
combinations in one pass. Without participation caps, market impact and limit
orders it matches the bar-by-bar ``apps.backtesting.engine.simulate`` rules:

- a signal is a target position per bar: ``-1`` short, ``0`` flat, ``1`` long;
- the signal from bar ``i`` trades at the open of bar ``i + 1``; the last
  signal never trades because there is no later bar;
- a target change rebalances the whole equity at that open, with no leverage;
- slippage is applied against the trade direction and fees are charged on
  the traded notional;
- equity is marked at each bar close, open positions are closed at the last
  close with normal costs, and an account that reaches zero stops at zero.

Everything here is pure: inputs are price and signal arrays, outputs are
NumPy arrays and plain dictionaries. No Django imports.
"""

import itertools
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from ._array import as_float_array
from .execution import ExecutionAssumptions, periods_per_year_for
from .risk import (
    annualized_return,
    annualized_volatility,
    calmar_ratio,
    max_drawdown,
    sharpe_ratio,
    sortino_ratio,
)

SIGNAL_VALUES = (-1, 0, 1)

@dataclass(frozen=True)
class VectorizedResult:
    """Outcome of one vectorized simulation."""

    final_equity: float
    equity: np.ndarray
    returns: np.ndarray
    metrics: dict


@dataclass(frozen=True)
class ParameterEvaluation:
    """Outcome of one parameter combination in a grid search."""

    parameters: dict
    final_equity: float
    metrics: dict


def _price_array(values, name: str) -> np.ndarray:
    array = as_float_array(values, name=name, min_size=2)
    if np.any(array <= 0):
        raise ValueError(f"{name} must be greater than zero.")
    return array


def _whole_signals(values, *, name: str) -> np.ndarray:
    try:
        array = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be numeric.") from None
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must not contain NaN or infinite values.")
    rounded = np.rint(array)
    if not np.all(array == rounded):
        raise ValueError(f"{name} must contain whole numbers: -1, 0 or 1.")
    if not np.all(np.isin(rounded, SIGNAL_VALUES)):
        raise ValueError(f"{name} must contain only -1, 0 or 1.")
    return rounded.astype(np.int8)


def _signal_row(signals, bars: int) -> np.ndarray:
    try:
        array = np.asarray(signals)
    except (TypeError, ValueError):
        raise ValueError("signals must be numeric.") from None
    if array.ndim != 1:
        raise ValueError("signals must be one-dimensional.")
    if array.size != bars:
        raise ValueError("signals must have one entry per bar.")
    return _whole_signals(array, name="signals")


def _signal_matrix(signal_grid, bars: int) -> np.ndarray:
    try:
        array = np.asarray(signal_grid)
    except (TypeError, ValueError):
        raise ValueError("signal_grid must be numeric.") from None
    if array.ndim != 2:
        raise ValueError("signal_grid must be two-dimensional (combinations x bars).")
    if array.shape[0] < 1:
        raise ValueError("signal_grid needs at least one combination.")
    if array.shape[1] != bars:
        raise ValueError("signal_grid must have one entry per bar.")
    return _whole_signals(array, name="signal_grid")


def _optional(value) -> float | None:
    number = float(value)
    if not np.isfinite(number):
        return None
    if number == 0.0:
        return 0.0
    return number


def _simulate_row(
    opens: list,
    closes: list,
    targets: np.ndarray,
    event_bars: np.ndarray,
    *,
    capital: float,
    fee_rate: float,
    buy_mult: float,
    sell_mult: float,
) -> tuple[list, int, float, int]:
    """Simulate one row of target positions on Python float lists.

    ``targets[i]`` is the position wanted during bar ``i`` and
    ``event_bars`` holds the bars after the first where the target changes.
    Equity between two events is ``cash + quantity * close``, so segments
    are filled in one list comprehension and the loop only visits events.
    """
    bars = len(closes)
    equity = [0.0] * bars
    cash = capital
    quantity = 0.0
    trade_count = 0
    turnover = 0.0
    bars_in_market = 0
    segment_start = 0
    alive = True

    for event in (*event_bars.tolist(), bars):
        if not alive:
            break
        stop = int(event)
        length = stop - segment_start
        if length > 0:
            if quantity == 0.0:
                equity[segment_start:stop] = [cash] * length
            else:
                segment = [
                    cash + quantity * close
                    for close in closes[segment_start:stop]
                ]
                wiped_at = None
                for offset, value in enumerate(segment):
                    if value <= 0.0:
                        wiped_at = offset
                        break
                if wiped_at is None:
                    equity[segment_start:stop] = segment
                    bars_in_market += length
                else:
                    wipe_index = segment_start + wiped_at
                    if wiped_at:
                        equity[segment_start:wipe_index] = segment[:wiped_at]
                    equity[wipe_index:stop] = [0.0] * (stop - wipe_index)
                    trade_count += 1
                    turnover += abs(quantity) * closes[wipe_index]
                    bars_in_market += wiped_at + 1
                    cash = 0.0
                    quantity = 0.0
                    alive = False
                    break

        if stop == bars:
            break
        # Target changes at this bar: trade at the open.
        open_price = opens[stop]
        close_price = closes[stop]
        new_target = int(targets[stop])
        equity_at_open = cash + quantity * open_price
        if equity_at_open <= 0.0:
            if quantity != 0.0:
                trade_count += 1
                turnover += abs(quantity) * close_price
            cash = 0.0
            quantity = 0.0
            alive = False
            equity[stop:] = [0.0] * (bars - stop)
            break
        if new_target == 0:
            new_quantity = 0.0
        else:
            enter_price = open_price * buy_mult if new_target > 0 else open_price * sell_mult
            new_quantity = new_target * equity_at_open / (enter_price * (1.0 + fee_rate))
        delta = new_quantity - quantity
        if delta != 0.0:
            trade_price = open_price * buy_mult if delta > 0.0 else open_price * sell_mult
            fee = abs(delta) * trade_price * fee_rate
            cash = cash - delta * trade_price - fee
            turnover += abs(delta) * trade_price
            trade_count += 1
        quantity = new_quantity
        segment_start = stop

    if alive and quantity != 0.0:
        last_close = closes[-1]
        price = last_close * sell_mult if quantity > 0.0 else last_close * buy_mult
        fee = abs(quantity) * price * fee_rate
        cash = cash + quantity * price - fee
        turnover += abs(quantity) * price
        trade_count += 1
        equity[-1] = cash

    return equity, trade_count, turnover, bars_in_market


def _simulate_rows(
    opens: np.ndarray,
    closes: np.ndarray,
    signals: np.ndarray,
    assumptions: ExecutionAssumptions,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Run the execution rules for every signal row.

    Returns ``(equity, returns, trade_count, turnover, bars_in_market)`` where
    ``equity`` has shape ``(rows, bars)`` and the other arrays have one
    entry per row.
    """
    rows, bars = signals.shape
    capital = assumptions.initial_capital
    fee_rate = assumptions.fee_rate
    buy_mult = 1.0 + assumptions.slippage
    sell_mult = 1.0 - assumptions.slippage

    opens_list = [float(value) for value in opens]
    closes_list = [float(value) for value in closes]
    targets = np.zeros((rows, bars), dtype=np.int8)
    if bars > 1:
        targets[:, 1:] = signals[:, :-1]
    changes = np.zeros((rows, bars), dtype=bool)
    if bars > 1:
        changes[:, 1:] = targets[:, 1:] != targets[:, :-1]

    equity = np.empty((rows, bars), dtype=np.float64)
    trade_count = np.zeros(rows, dtype=np.int64)
    turnover = np.zeros(rows, dtype=np.float64)
    bars_in_market = np.zeros(rows, dtype=np.int64)
    for row in range(rows):
        row_equity, row_trades, row_turnover, row_bars = _simulate_row(
            opens_list,
            closes_list,
            targets[row],
            np.flatnonzero(changes[row]),
            capital=capital,
            fee_rate=fee_rate,
            buy_mult=buy_mult,
            sell_mult=sell_mult,
        )
        equity[row] = row_equity
        trade_count[row] = row_trades
        turnover[row] = row_turnover
        bars_in_market[row] = row_bars

    previous = np.empty_like(equity)
    previous[:, 0] = capital
    previous[:, 1:] = equity[:, :-1]
    positive = previous > 0.0
    ratio = np.ones_like(equity)
    np.divide(equity, previous, out=ratio, where=positive)
    returns = np.where(positive, ratio - 1.0, 0.0)
    return equity, returns, trade_count, turnover, bars_in_market


def _metrics_for_row(
    equity_row: np.ndarray,
    returns_row: np.ndarray,
    *,
    initial_capital: float,
    trade_count: int,
    turnover: float,
    bars_in_market: int,
    first_close: float,
    last_close: float,
    periods_per_year: int,
) -> dict:
    final_equity = float(equity_row[-1])
    total_return = final_equity / initial_capital - 1.0
    path = np.concatenate(([initial_capital], equity_row))
    if np.min(path) <= 0.0:
        drawdown = 1.0
    else:
        drawdown = max_drawdown(path)

    annualized = None
    volatility = None
    sharpe = None
    sortino = None
    calmar = None
    if returns_row.size >= 2:
        if np.all(returns_row > -1.0):
            try:
                annualized = _optional(
                    annualized_return(returns_row, periods_per_year=periods_per_year)
                )
            except ValueError:
                annualized = None
        volatility = _optional(
            annualized_volatility(returns_row, periods_per_year=periods_per_year)
        )
        sharpe = _optional(
            sharpe_ratio(returns_row, periods_per_year=periods_per_year)
        )
        sortino = _optional(
            sortino_ratio(returns_row, periods_per_year=periods_per_year)
        )
    if returns_row.size >= 1 and np.all(returns_row > -1.0) and drawdown > 0.0:
        try:
            calmar = _optional(
                calmar_ratio(returns_row, periods_per_year=periods_per_year)
            )
        except ValueError:
            calmar = None

    buy_and_hold = (
        float(last_close / first_close - 1.0) if first_close > 0.0 else None
    )
    return {
        "periods_per_year": periods_per_year,
        "final_equity": final_equity,
        "total_return": float(total_return),
        "annualized_return": annualized,
        "annualized_volatility": volatility,
        "max_drawdown": float(drawdown),
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "calmar_ratio": calmar,
        "number_of_trades": int(trade_count),
        "buy_and_hold_return": buy_and_hold,
        "exposure": float(bars_in_market) / equity_row.size if equity_row.size else 0.0,
        "turnover": float(turnover) / initial_capital if initial_capital > 0.0 else 0.0,
    }


def simulate_positions(
    opens,
    closes,
    signals,
    *,
    initial_capital: float = 1000.0,
    fee_rate: float = 0.0,
    slippage_bps: float = 0.0,
    timeframe: str = "1d",
    market: str = "crypto",
) -> VectorizedResult:
    """Simulate one target-position signal series on open/close prices.

    ``signals[i]`` is the target position (-1, 0 or 1) decided at the close
    of bar ``i`` and executed at the open of bar ``i + 1``.
    """
    opens_array = _price_array(opens, "opens")
    closes_array = _price_array(closes, "closes")
    if opens_array.size != closes_array.size:
        raise ValueError("opens and closes must have the same length.")
    signal_row = _signal_row(signals, opens_array.size)
    assumptions = ExecutionAssumptions(
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
    )
    periods_per_year = periods_per_year_for(timeframe, market)
    equity, returns, trade_count, turnover, bars_in_market = _simulate_rows(
        opens_array, closes_array, signal_row.reshape(1, -1), assumptions
    )
    metrics = _metrics_for_row(
        equity[0],
        returns[0],
        initial_capital=assumptions.initial_capital,
        trade_count=int(trade_count[0]),
        turnover=float(turnover[0]),
        bars_in_market=int(bars_in_market[0]),
        first_close=float(closes_array[0]),
        last_close=float(closes_array[-1]),
        periods_per_year=periods_per_year,
    )
    return VectorizedResult(
        final_equity=float(equity[0, -1]),
        equity=equity[0].copy(),
        returns=returns[0].copy(),
        metrics=metrics,
    )


def parameter_combinations(grid: Mapping) -> list[dict]:
    """Return every combination of a parameter grid in a deterministic order.

    Keys are sorted and the cartesian product follows the order of values in
    each list, so the same grid always produces the same combination order.
    """
    if not isinstance(grid, Mapping) or not grid:
        raise ValueError("grid must be a non-empty mapping of parameter values.")
    keys = sorted(grid)
    choices = []
    for key in keys:
        raw = grid[key]
        if isinstance(raw, (str, bytes)):
            values = [raw]
        else:
            try:
                values = list(raw)
            except TypeError:
                raise ValueError(f"grid[{key!r}] must be a sequence of values.") from None
        if not values:
            raise ValueError(f"grid[{key!r}] must have at least one value.")
        choices.append(values)
    return [dict(zip(keys, combo)) for combo in itertools.product(*choices)]


def explore_parameters(
    opens,
    closes,
    signal_grid,
    *,
    parameters,
    initial_capital: float = 1000.0,
    fee_rate: float = 0.0,
    slippage_bps: float = 0.0,
    timeframe: str = "1d",
    market: str = "crypto",
) -> list[ParameterEvaluation]:
    """Evaluate many parameter combinations in one vectorized pass.

    ``signal_grid`` has one row of target-position signals per combination
    and ``parameters`` holds the matching parameter dictionary for each row.
    Results are returned in the same order as the input rows.
    """
    opens_array = _price_array(opens, "opens")
    closes_array = _price_array(closes, "closes")
    if opens_array.size != closes_array.size:
        raise ValueError("opens and closes must have the same length.")
    matrix = _signal_matrix(signal_grid, opens_array.size)
    parameter_list = list(parameters)
    if len(parameter_list) != matrix.shape[0]:
        raise ValueError("parameters must have one entry per signal_grid row.")
    if not all(isinstance(item, Mapping) for item in parameter_list):
        raise ValueError("each parameters entry must be a mapping.")
    assumptions = ExecutionAssumptions(
        initial_capital=initial_capital,
        fee_rate=fee_rate,
        slippage_bps=slippage_bps,
    )
    periods_per_year = periods_per_year_for(timeframe, market)
    equity, returns, trade_count, turnover, bars_in_market = _simulate_rows(
        opens_array, closes_array, matrix, assumptions
    )
    results = []
    for row, item in enumerate(parameter_list):
        metrics = _metrics_for_row(
            equity[row],
            returns[row],
            initial_capital=assumptions.initial_capital,
            trade_count=int(trade_count[row]),
            turnover=float(turnover[row]),
            bars_in_market=int(bars_in_market[row]),
            first_close=float(closes_array[0]),
            last_close=float(closes_array[-1]),
            periods_per_year=periods_per_year,
        )
        results.append(
            ParameterEvaluation(
                parameters=dict(item),
                final_equity=float(equity[row, -1]),
                metrics=metrics,
            )
        )
    return results
