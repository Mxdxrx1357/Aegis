# 0024 — Candle quality checks

## Context

Stored candles can have gaps, old data or sudden price jumps. Bad data makes
backtests look better or worse than reality.

## Decision

- Add read-only `apps.markets.quality.check_candle_quality`.
- For a fixed interval timeframe it reports the newest timestamp, whether the
  newest candle is stale (older than two bars, at least one hour), the number
  of missing expected bars between first and last stored candle, and candles
  whose close moved more than 25% from the previous close.
- `status` is `ok` when no warning exists, `warning` when any check reports a
  problem, and `error` when no candle exists.
- Expose `GET /api/v1/instruments/{id}/quality/?timeframe=1h` to any signed-in
  user. Market data is shared, so no workspace check applies.
- Checks are advisory. Backtests are not blocked on warnings yet.

## Consequences

- Users and dashboards can warn before running a backtest on bad data.
- The check scans up to 50000 candles per request. This is read-only and does
  not change stored data.
- A 25% jump threshold can warn on volatile assets. The caller sees samples
  and can judge the warning.
