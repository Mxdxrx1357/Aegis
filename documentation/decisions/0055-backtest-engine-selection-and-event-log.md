# 0055 - Backtest engine selection and event log persistence

## Status

Accepted (M3 · Build quantitative engine).

## Context

ADR 0053 and ADR 0054 added two simulation models to the quantitative engine:
the Decimal bar-by-bar backtester and the event-driven engine with an order
lifecycle, partial fills, rejections, limit orders and time-to-live. The
backtest API, persistence layer and verification flow still always used the
bar engine, so the event engine was only reachable from Python.

The M3 exit criterion is that a strategy evaluated repeatedly against
identical inputs produces reproducible results. Stored runs must therefore
record which engine produced them, replay with the same engine during
verification, and keep the event-level output for auditing.

## Decision

1. **Engine selection on `BacktestRun`.** `engine` is `bar` (default,
   existing behaviour) or `event`. `order_time_to_live_bars` is an optional
   positive integer for event runs. Migration `backtesting.0011` adds the
   fields plus database constraints: the engine must be `bar` or `event`,
   time-to-live must be at least 1 when set, and time-to-live is only allowed
   on event runs. Existing rows become `bar` runs with empty event data.

2. **API and services accept the choice.** `POST .../backtests/` accepts
   `engine` and `order_time_to_live_bars`; both the serializer and
   `create_backtest_run` validate them. Event runs additionally require a
   participation rate above zero when one is given and a limit offset below
   10000 bps. `create_parameter_sweep` and `create_walk_forward` accept and
   thread both options to every run they create. `execute_backtest` forwards
   them when it creates its own run.

3. **Per-engine version and cache key.** `backtesting.services` maps
   `bar -> aegis-backtest-v3` (the bar engine's `ENGINE_VERSION`) and
   `event -> aegis-event-v1` (the event engine's `ENGINE_VERSION`). The
   recorded `engine_version`, the cache key and the audit trail all use this
   mapping, and the cache key also includes `engine` and
   `order_time_to_live_bars`, so identical requests on different engines
   never share a cached run.

4. **Event output is persisted.** Event runs store fills in `trades` with an
   extra `order_id`, and additionally store:
   - `order_events`: one row per lifecycle step with sequence number, UTC
     timestamp, order id, status, side, order type, order quantity, cumulative
     filled quantity, fill quantity, price, fee and reason;
   - `portfolio`: one row per bar close with timestamp, cash, position,
     equity and realized PnL.
   Money and quantities are decimal strings, timestamps use the same ISO
   format as the equity curve. Bar runs keep both lists empty.

5. **Verification replays the run's own engine.** `verify_backtest_run`
   re-executes the strategy and simulation with the stored engine and
   compares metrics, equity curve, trades, order events and portfolio
   snapshots. `engine_changed` compares the stored `engine_version` with
   the version expected for that run's engine. Detail responses include
   `engine`, `order_time_to_live_bars`, `order_events` and `portfolio`;
   list responses include the first two.

## Consequences

- The event engine is available through the existing backtest workflow,
  including sweeps and walk-forward studies, without a new endpoint.
- Stored event runs are self-describing: the lifecycle log, fills, portfolio
  snapshots and engine version are enough to audit and re-verify a run.
- Portfolio backtests still run their legs on the bar engine; the dashboard
  does not yet visualise order events.
- Response payloads for event runs are larger because of the two new JSON
  lists; list endpoints still omit them, and bar runs are unchanged.
