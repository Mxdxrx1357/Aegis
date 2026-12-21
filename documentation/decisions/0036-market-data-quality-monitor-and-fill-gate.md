# 0036 — Market data quality monitor and paper fill gate

## Context

Candle quality checks only reported gaps, stale data and large price jumps for
one instrument. Paper fills did not check candle quality, so stale or bad data
could still fill orders.

## Decision

Extend `apps.markets.quality.check_candle_quality` to report:

- stale newest candle against the timeframe tolerance,
- missing bars inside the timeframe grid,
- duplicate bars: repeated timestamps or consecutive identical OHLCV rows,
- price outliers: close-to-close moves above 25%,
- clock drift: timestamps more than five minutes in the future.

The summary uses `ok`, `warning` or `error`. `market_quality_status` groups
active instruments by market and returns a status per market and per
instrument. `GET /api/v1/instruments/quality/` serves this shared view.

Paper fills call `paper_data_quality_error` on recent bars before any fill,
including pending limit orders. A quality problem raises the validation key
`data_quality` and blocks the fill. `PAPER_DATA_QUALITY_BLOCK_ENABLED` can turn
the gate off for a controlled migration. `PAPER_QUALITY_RECENT_BARS` sets the
recent window used for the gate.

When a strategy link sees bad data, the safety pause system pauses the link
and raises a `safety_pause` alert. The database unique constraint still
prevents two stored rows with the same instrument, timeframe and timestamp.
The duplicate monitor checks the feed for repeated bars from the source.

Tests run with the gate disabled by default because older tests use fixed
historical candles. Tests for the gate turn it on with
`override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)`.

## Consequences

Bad or stale data can no longer produce paper fills. Historical gaps outside
the recent window do not block trading forever. The higher outlier threshold
still allows normal large market moves; operators can review warnings on
`/operations`.
