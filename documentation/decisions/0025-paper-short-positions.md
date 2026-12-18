# 0025 — Short positions in paper trading

## Context

ADR 0014 limited paper accounts to long positions. Backtests already support
short target positions (-1), so a strategy that shorts could not run the same
way in paper trading. Sells above the held quantity were rejected.

## Decision

- Positions are signed net quantities. Positive means long and negative means
  short. `held_quantity` returns the signed net quantity.
- A sell can reduce a long, open a short or grow a short. A buy can reduce a
  short, open a long or grow a long. No margin or borrow fee is modelled.
- An order that flips a position (long to short or short to long) closes the
  old position at the average cost and opens the remainder at the fill price.
  Position snapshots use the same weighted average cost rule.
- Position value is `quantity * price`, so a short has a negative market
  value. Unrealised profit is `(price - average_cost) * quantity`, which gives
  the correct sign for both long and short positions. Equity stays
  `cash + positions value`.
- Risk limits:
  - `max_order_value` still applies to every order.
  - `max_position_value` checks absolute position value and applies to orders
    that increase exposure in either direction. Orders that reduce or close a
    position always pass.
  - `daily_loss_limit` blocks orders that increase exposure in either
    direction once today's loss reaches the limit. Reducing orders pass.
  - Daily loss uses UTC day-start equity rebuilt from signed positions.
- Automatic links follow target positions: signal 1 targets `+quantity`,
  0 targets flat and -1 targets `-quantity`. The link places the market order
  needed to move from the current signed position to the target. The existing
  unique `(source_link, source_candle_at)` constraint still prevents duplicate
  orders.
- The `/paper` page shows a position side (Long or Short), signal -1 as
  Short, and the help text no longer says long-only.

## Consequences

- Paper trading and backtests now use the same -1, 0, 1 target convention.
- A short sale adds cash and a negative position value to equity. Losses on a
  short are not capped and can use the account cash balance.
- Existing long-only tests for "sell more than held" are replaced by short
  position tests.
