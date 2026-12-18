# 0023 — Extended backtest analysis and trade export

## Context

Backtest runs stored return, risk ratios, the equity curve and trades. Users
need quick context: did the strategy beat buy-and-hold, how often did closed
trades win, how long was capital exposed, and how much did the strategy trade?

## Decision

`simulate` adds four metrics to the stored metrics object:

- `buy_and_hold_return`: last close divided by first close, minus one.
- `win_rate`: share of closing trades with positive realised profit, based on
  weighted average entry cost. `None` when no trade closed a position.
- `exposure`: share of bars with a non-zero position after execution.
- `turnover`: total traded notional divided by initial capital.

Add `GET .../backtests/{run_id}/trades.csv/` to download stored trades as
CSV with columns `timestamp,side,quantity,price,fee`. Any workspace member
can read it; non-members get 404.

## Consequences

- Existing runs keep their old metrics until they run again.
- Metrics stay in `float64`. Stored money and prices remain decimal strings.
- Walk-forward splits and parameter sweeps are not part of this change.
