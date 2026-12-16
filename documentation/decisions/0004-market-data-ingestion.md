# ADR 0004: Market Data Ingestion

## Status

Accepted (milestone 4).

## Context

Market data arrives from many sources: exchange APIs, vendor exports, CSV
files. The same bar can arrive twice. Feeds can send bad rows: impossible OHLC
values, missing timezone, or a timestamp that is not on the bar grid. The
database must keep one copy of each bar and must reject impossible data. The
ingestion code must stay testable without a network connection.

## Decision

1. **Adapters are separate from storage.**
   - A `MarketDataAdapter` has one method, `fetch_candles`, and returns
     `CandleRecord` rows. Adapters do not touch the database.
   - `CandleCSVAdapter` is the first adapter. It reads CSV text with columns
     `timestamp, open, high, low, close, volume` (`volume` is optional).
   - Provider adapters (exchanges, data vendors) plug in later with the same
     interface.

2. **`ingest_candles` owns validation and writes.**
   - Every row goes through `validate_record`: timezone-aware timestamp,
     alignment to the timeframe grid, `Decimal` values only, positive prices,
     valid OHLC, non-negative volume.
   - Invalid rows are not written. They are returned in
     `IngestionResult.rejected` with the input index and a reason. One bad row
     does not drop the good rows of the batch.
   - If a timestamp appears twice in one batch, the last row wins.
   - Valid rows are written in one transaction with
     `bulk_create(update_conflicts=True)` on
     `(instrument, timeframe, timestamp)`. A repeated delivery updates the
     existing row. The database unique constraint is the final authority.
   - `IngestionResult` reports `inserted`, `updated` and `rejected`.

3. **Alignment grid (UTC).**
   - `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`: whole multiples from midnight
     UTC.
   - `1w`: Monday 00:00 UTC.
   - `1mo`: day 1, 00:00 UTC.

4. **Read API.**
   - `GET /api/v1/instruments/` and `GET /api/v1/instruments/{id}/` expose the
     shared instrument list. Filters: `market`, `exchange`, `search`.
   - `GET /api/v1/instruments/{id}/candles/` returns candles oldest first.
     `timeframe` is required. `start` and `end` must be ISO 8601 with a
     timezone offset. `limit` defaults to 500 and is capped at 1000.
   - Candle reads are rate limited per user (`candle_read`, 60/min).
   - Decimal values are serialised as strings, so no precision is lost in JSON.

## Consequences

- Ingestion is idempotent: the same batch can be sent again without duplicates.
- Bad rows are visible to callers instead of crashing the whole batch.
- Gaps and missing bars, stale feeds, corporate actions and exchange sessions
  are not solved by the CSV adapter. Provider adapters and scheduled jobs
  (milestone 4 next step) must handle them.
- Ingestion is not yet scheduled by Celery. Callers invoke `ingest_candles` or
  `ingest_from_adapter` directly.
