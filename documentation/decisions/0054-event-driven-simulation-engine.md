# 0054 - Event-driven simulation engine

## Status

Accepted (M3 · Build quantitative engine).

## Context

The quantitative engine needs two execution models (roadmap Phase 4): the
vectorized research engine from ADR 0053 for fast experimentation, and an
event-driven simulation engine with chronological market events, an order
lifecycle, partial fills and rejections, cost models, portfolio state
transitions and deterministic event replay. Both must share domain
definitions and documented execution assumptions.

The bar-by-bar backtester (`apps.backtesting.engine`) already has the
authoritative `Decimal` rules, but it models trades as side effects of
target changes rather than as orders, and it cannot represent a partially
filled order that keeps working, a rejected order or an order that expires.
The vectorized engine is float64 research code and has no order concept at
all.

## Decision

1. **New module `apps.backtesting.event_engine`.** It is pure Python (no
   Django imports) and uses `Decimal` for money and quantities, like the bar
   engine. `simulate_events(candles, signals, ...)` takes capital, fee rate
   and slippage from the shared `ExecutionAssumptions` (either directly via
   `assumptions` or through the `initial_capital` / `fee_rate` /
   `slippage_bps` overrides, never both). Optional venue constraints are
   `max_participation_rate`, `market_impact_bps`, `limit_offset_bps` and
   `order_time_to_live_bars`.

2. **Chronological market events and order intent.** Bars are validated and
   processed in timestamp order. As in ADR 0013, `signals[i]` is the target
   position decided at the close of bar `i` and becomes an order at the open
   of bar `i + 1`; the last signal never trades. Each target change produces
   one order sized from equity at that open and the execution price estimate,
   with no leverage. A target of `0` closes the position. A new target
   supersedes a working order: its remainder is cancelled with reason
   `superseded` and a fresh order is created.

3. **Explicit order lifecycle.** Every order is recorded through
   `created -> validated -> submitted -> acknowledged -> partially_filled ->
   filled`, or ends in `rejected`, `cancelled` or `expired`. Reasons are
   machine-readable: `no_liquidity` (no bar volume under a participation
   cap, rejected before acknowledgement and retried by a later signal bar),
   `invalid_quantity`, `invalid_price`, `insufficient_equity`,
   `superseded`, `time_to_live`, `insolvency` and `end_of_data`.
   `orders` are numbered `O000001`, `O000002`, ... in creation order.

4. **Fills, partial fills and costs.**
   - Market orders fill at the bar open. Slippage moves the price against the
     trade direction (`buy: p * (1 + slip)`, `sell: p * (1 - slip)`) and
     market impact is `(fill_quantity / bar_volume) * impact_bps` applied
     against the direction; size is estimated from the unimpacted price as in
     the bar engine.
   - Limit orders rest at a fixed price offset from the creation bar's open
     (buy below, sell above). They fill at the limit price without slippage
     or impact when the bar range crosses it (buy: `low <= limit`, sell:
     `high >= limit`), and otherwise keep working, with a new bar counted
     against their time-to-live.
   - A participation cap limits each fill to
     `bar_volume * max_participation_rate`. Any remainder stays working on
     later bars and appears as `partially_filled`; the order is `filled`
     when nothing remains. An unfilled order expires after
     `order_time_to_live_bars` bars (the creation bar counts as the first).
   - Fees are `fill_notional * fee_rate` on every fill, including limit
     fills and the final liquidation.

5. **Portfolio state transitions.** Cash, position, weighted-average cost and
   realized PnL are updated on every fill. One `PortfolioSnapshot` per bar
   records cash, position, equity (`cash + position * close`) and realized
   PnL. If equity reaches zero or below, working orders are cancelled, the
   position is liquidated at the bar close with zero fee (reason
   `insolvency`) and the account is halted at zero equity. Any position left
   at the last bar is closed at the last close with normal costs and impact
   (reason `final_liquidation`), so final equity is cash only.

6. **Deterministic event replay.** Every lifecycle step (`OrderEvent`) and
   every fill (`EventFill`) carries a global sequence number; together they
   form `1..N` with no gaps. Running identical inputs produces equal results,
   event logs, fills and snapshots (`ENGINE_VERSION = "aegis-event-v1"`).
   `replay_fills(fills, initial_capital=...)` re-applies recorded fills to an
   empty portfolio and reproduces the engine's final cash and position.

7. **Shared metrics and tested equivalence.** Metrics reuse
   `compute_metrics` and the trade statistics from the bar engine, so both
   engines report the same keys. `tests.test_backtesting_event_engine`
   compares the event engine with `simulate` and `simulate_positions` on
   long, short, flat, flip, fee, slippage and wiped-out series: with market
   orders and no participation cap, impact or limit offset, fills, equity
   curves and final equity match the bar engine exactly. Event-only behaviors
   (partial fills, zero-volume rejection, resting and expiring limit orders,
   superseded orders, impact on partial fills, open-gap insolvency) are
   covered by hand-checked tests.

## Consequences

- Strategies can be simulated against explicit orders with realistic venue
  frictions, and the event log is a natural starting point for the simulated
  OMS in M4.
- The bar engine remains the Decimal authoritative backtester for stored
  `BacktestRun` rows until an integration slice selects engines per run.
- The event engine is intentionally uncapped in history length and validates
  its inputs strictly; callers that persist runs must keep enforcing their
  own limits (for example `MAX_BACKTEST_CANDLES`).
- Limit orders, time-to-live and partial fills are event-engine features and
  are not expected to match the bar engine's simplified limit/cap handling.
