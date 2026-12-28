# 0053 - Shared execution model and vectorized research engine

## Status

Accepted (M3 · Build quantitative engine).

## Context

M3 builds the quantitative engine with two execution models: a vectorized
research engine for fast experimentation and parameter exploration, and an
event-driven simulation engine with an explicit order lifecycle. Both must
share domain definitions and documented execution assumptions (roadmap
Phase 4).

The existing bar-by-bar backtest engine in `apps.backtesting.engine` already
implements the core rules (ADR 0013): next-open execution of target positions,
fees, direction-aware slippage, participation caps, market impact and limit
offsets, with `Decimal` arithmetic and a 5000-candle limit. It is the
authoritative production backtester, but its sequential per-bar loop cannot
evaluate large parameter grids or long histories in one pass, and the
timeframe-to-periods table was defined inside that Django app rather than in
the pure analytics package.

## Decision

1. **Shared execution model in `apps.analytics.execution`.**
   `ExecutionAssumptions(initial_capital, fee_rate, slippage_bps)` validates
   the cost inputs once and exposes `buy_price`, `sell_price`, `slippage`
   and `fee` helpers in float64. The timeframe constants and
   `periods_per_year_for(timeframe, market)` moved there from
   `apps.backtesting.engine`, which now imports them and still raises
   `BacktestInputError` for unknown timeframes. Both simulation engines
   take their capital and cost rules from `ExecutionAssumptions`.

2. **Vectorized research engine in `apps.analytics.vectorized`.**
   Still pure (NumPy and the standard library only; no Django). It runs the
   same rules as the bar engine when participation caps, market impact and
   limit orders are not used: target positions -1/0/1 decided at a bar close
   execute at the next open, rebalance the whole equity without leverage,
   pay slippage against the trade direction and fees on traded notional, mark
   equity at each close, close open positions at the last close with normal
   costs and stop at zero if equity reaches zero.
   - `simulate_positions(opens, closes, signals, ...)` returns a
     `VectorizedResult` with the equity array, per-bar returns and metrics
     computed by the analytics risk functions plus exposure, turnover and
     buy-and-hold return. Undefined ratios are `None`.
   - `explore_parameters(opens, closes, signal_grid, parameters=..., ...)`
     evaluates many signal rows in one call, returning one
     `ParameterEvaluation` per parameter set in input order.
   - `parameter_combinations(grid)` returns a deterministic cartesian product
     (sorted keys, rightmost key varies fastest).
   - The engine only visits bars where a target changes: between changes
     equity is `cash + quantity * close`, so segments are filled in bulk
     instead of recomputing every bar through NumPy.

3. **Equivalence is tested against the Decimal engine.**
   `tests.test_analytics_vectorized` compares the vectorized engine with
   `apps.backtesting.engine.simulate` on long, short, flat, flip, fee,
   slippage, intraday-equity and wiped-account cases. Float64 results must
   agree within 1e-6 relative tolerance; ratios are compared relatively
   because annualisation magnifies tiny rounding differences.

4. **Bug fix in the bar engine.**
   The equivalence tests found that `compute_metrics` left `annualized`
   unbound whenever the equity path touched zero (drawdown 1.0), raising
   `UnboundLocalError` for wiped-out accounts. It now initialises
   `annualized = None` before the guard as intended.

## Consequences

- Research notebooks and future API endpoints can evaluate parameter grids
  over long histories quickly without running a sandbox task per combination.
- Both engines read the same cost and annualisation definitions, so the
  event-driven engine can reuse them directly.
- The vectorized engine is float64 research code only. Persisted backtests,
  paper fills and ledger money stay in `Decimal` on the bar engine.
- Because `tests.test_analytics_purity` restricts imports in
  `apps.analytics`, the allowlist now includes the harmless stdlib helpers
  `collections`, `dataclasses` and `itertools` next to `math`.
