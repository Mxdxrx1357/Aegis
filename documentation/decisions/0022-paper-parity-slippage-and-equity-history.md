# 0022 — Paper parity: slippage and daily equity history

## Context

Paper trading fills already charged a fee, but they used the raw candle close
with no slippage. Backtests apply slippage against the trade direction. A
second gap was the lack of stored equity history for paper accounts.

## Decision

- Add `slippage_bps` to `PaperAccount` (default 0, must be at least 0 and less
  than 10000). The API accepts it on account creation.
- Market orders adjust the latest close by the account slippage against the
  side: buy price is `close * (1 + slip)` and sell price is
  `close * (1 - slip)`. Risk checks use the adjusted price.
- Limit orders still fill at their limit price without slippage, because the
  limit is the price the user accepted.
- Fees stay `quantity * price * fee_rate` on the fill price.
- Add `PaperEquitySnapshot`: one row per account and UTC day with cash,
  positions value and equity. The unique key is `(account, recorded_for)`.
- `record_equity_snapshot` upserts today's row from a fresh account read.
  Celery Beat runs `record_paper_equity_snapshots` once per day.
- Add `GET .../paper/accounts/{account_id}/equity-history/`, returning the
  latest 365 daily rows oldest first.

## Consequences

- Paper fills with slippage match backtest cost behavior more closely.
- Short positions remain future work. Paper accounts are still long-only.
- The daily snapshot is a separate table and does not slow order placement.
  Intraday equity remains the live account snapshot.
