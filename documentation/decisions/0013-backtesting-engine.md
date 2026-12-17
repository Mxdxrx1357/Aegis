# ADR 0013: Backtesting Engine, Costs and Results

## Status

Accepted (milestone 6).

## Context

A backtest must turn validated strategy signals into fills, cash flows and
performance metrics using stored candles. It must not look into the future,
must model fees and slippage, must keep stored money in `Decimal`, and must
store which exact strategy version, instrument and parameters produced the
result (ADR 0008, ADR 0010). Failed sandbox runs must not leak internals to
clients (ADR 0011).

## Decision

1. **Signal timing.**
   - A signal is a target position per bar: -1 short, 0 flat, 1 long.
   - The signal from bar `i` is executed at the open of bar `i + 1`. This
     avoids look-ahead bias. The last signal never trades because there is no
     later bar.
   - When the target changes, the position is rebalanced at that open to the
     equity value at the open divided by the execution price and fee
     allowance. No leverage is used.

2. **Costs and marks.**
   - Slippage moves the execution price against the trade direction: buys pay
     `price * (1 + slippage_bps / 10000)` and sells receive
     `price * (1 - slippage_bps / 10000)`.
   - Each trade pays `abs(delta) * execution_price * fee_rate`.
   - Equity is marked at each bar close. Any open position is closed at the
     last bar close with normal costs so final equity is cash only.
   - If equity reaches zero or below (possible with short positions), trading
     stops and equity is fixed at zero.

3. **Storage.**
   - One `BacktestRun` row stores the workspace, strategy version, instrument,
     timeframe, range, capital, fee rate, slippage, parameter overrides,
     status, error message, metrics, equity curve and trade list.
   - Money values inside JSON are decimal strings. All simulation arithmetic
     uses `Decimal`.
   - Failed sandbox or output runs are stored with status `failed` and the
     generic message `The strategy sandbox failed.`. Details stay in logs.

4. **Metrics.**
   - The analytics package computes total return, annualised return,
     annualised volatility, max drawdown, Sharpe, Sortino and Calmar ratios
     from the equity path in `float64`. Undefined ratios are stored as `null`.
   - Annualisation uses fixed periods per year from the timeframe, assuming
     continuous markets (365 days for daily bars). Session-aware annualisation
     for equities and forex is later work.

5. **API and execution.**
   - `POST /api/v1/workspaces/{workspace_id}/backtests/` submits a backtest;
     `GET` lists runs; `GET .../backtests/{run_id}/` returns the full run.
   - Non-members get 404. Viewers read. Owners, admins and members submit.
   - Submission runs synchronously in v0.1 through the strategy runner
     (`DockerSandboxRunner` by default). A Celery task can call the same
     service later; synchronous execution keeps the API simple until Docker
     workers are deployed.
   - A range needs 2 to 5000 candles. Bad input returns 400 field errors.
     Sandbox errors return 502 with a generic detail and the failed run id.
   - Submissions are rate limited by the `backtest_submit` scope.

## Consequences

- Backtest tests use `FakeStrategyRunner` and hand-checked data sets; no
  Docker is needed in the unit suite.
- Results are immutable in practice because there is no update endpoint.
  Re-running creates a new row.
- The equity curve and trades are JSON columns. If curves become large, they
  can move to child tables later without changing the API shape.
- Deleting a strategy or workspace removes its backtest runs by cascade.
  Deleting an instrument is blocked while backtest runs reference it.
