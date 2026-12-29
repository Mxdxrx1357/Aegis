# 0084 - Provider-independent market data adapter contract

## Status

Accepted (Phase 12 follow-up - research reproducibility).

## Context

Market data came from several adapters: Binance Spot (crypto klines),
Kraken Spot (fallback crypto), Stooq (daily equities, ETFs and indices) and
the CSV reader used for manual backfills. They were written to a common
shape, but the shape lived in two places: `MarketDataAdapter` was declared
once in `apps.markets.ingestion` and again, `runtime_checkable`, in
`apps.markets.adapters.base`, and no test ran the same checks against every
adapter. The adapters also disagreed on edge cases: Binance trusted the
provider to honour the requested window, and the CSV reader neither checked
the timeframe or reversed windows, nor normalised timestamps to UTC, sorted
rows or collapsed repeated timestamps.

## Decision

- **One protocol.** `MarketDataAdapter` and `ProviderNotSupportedError` are
  defined once, in `apps.markets.ingestion`. The protocol is
  `runtime_checkable`, requires `provider_name` and declares
  `fetch_candles(*, instrument, timeframe, start, end) -> list[CandleRecord]`.
  `apps.markets.adapters.base` (and so `apps.markets.adapters`) re-exports
  the same classes, so both import paths are the same object.
- **A written contract.** `fetch_candles` returns the bars whose start time
  falls inside the inclusive window `[start, end]`: a list of
  `CandleRecord` values oldest first, one per timestamp, with timezone-aware
  UTC timestamps on the timeframe grid so every row passes
  `validate_record`. Rows the provider sends outside the window are dropped.
  Adapters never write to the database. Unsupported instruments or
  timeframes raise `ValueError` (preferably `ProviderNotSupportedError`);
  failed or unusable provider answers raise `MarketDataProviderError`.
  `provider_name` labels stored rows for provenance.
- **Adapters brought up to it.** `BinanceSpotAdapter` now drops rows outside
  the window and returns records sorted by timestamp. `CandleCSVAdapter`
  validates the timeframe, rejects a reversed window, converts timestamps to
  UTC, keeps the last row for a repeated timestamp and returns rows in
  ascending order.
- **Shared conformance suite.**
  `backend/tests/test_market_data_adapter_contract.py` defines one mixin of
  checks and runs it against Binance, Kraken, Stooq and the CSV reader with
  hand-built in-memory payloads (no network, no fixture files). The checks
  cover protocol membership and provenance, ascending valid UTC rows on the
  grid inside the window, window bounds given in another UTC offset,
  idempotent ingestion with the provider as source, unknown timeframes,
  naive and reversed bounds, each adapter's instrument scope, and - for
  transport adapters - provider errors and unusable payloads. A new adapter
  joins by subclassing the mixin and `TestCase` and configuring its
  fixtures.

## Consequences

- Ingestion, quality checks, backtests and the experiment registry can rely
  on one behaviour regardless of which provider produced the rows.
- Existing Binance fixtures and market tests pass unchanged; the extra
  filtering only removes rows the adapter previously passed through.
- The CSV reader still returns unaligned rows so ingestion can report them as
  rejected, but it now rejects unknown timeframes and reversed windows up
  front.
- `backend/tests/test_market_data_adapter_contract.py` runs 35 checks in a
  fraction of a second.