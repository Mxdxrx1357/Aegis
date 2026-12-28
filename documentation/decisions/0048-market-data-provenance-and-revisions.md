# 0048 — Market-data provenance and revision history

## Status

Accepted (M1 · Establish market-data reliability).

## Context

Candles can arrive from several sources: the Binance REST sync, the Kraken
fallback, the Stooq equities sync, the real-time Binance stream, CSV imports
and manual backfills. Repeated delivery is idempotent and updates the row in
place. That is good for availability but loses two facts:

- which provider wrote the current OHLCV values, and
- what the previous values were when a later delivery changed them.

Without those facts a repaired bar, a fallback provider or a corporate-action
adjustment cannot be audited or compared against the original data.

## Decision

1. **Current provenance lives on `Candle`.**
   - `source` (max 80 characters, blank allowed, indexed) labels the writer:
     `binance`, `kraken`, `stooq`, `csv`, `binance:stream`, or a caller
     label. Provider adapters publish `provider_name`; `ingest_from_adapter`
     uses it unless the caller passes `source=`.
   - `revision` (positive integer, default `1`) increments only when the
     stored OHLCV values change. Re-delivering identical values keeps the
     original revision and source; a blank legacy source may be filled in
     without counting as a revision.

2. **Superseded values live in `CandleRevision`.**
   - Written only when an update changes OHLCV values. It stores the old
     revision number, the source that wrote those values, the old OHLCV,
     `replaced_by_source`, and `replaced_at`.
   - Unique on `(candle, revision)`; cascades when the candle is deleted
     (for example retention pruning). Append-only ingestion creates no
     revision rows.

3. **Read surface.**
   - The candle list API includes `source` and `revision` on each bar.
   - Django admin lists both fields and exposes the revision history.

## Legacy backfill

Rows stored before this decision have a blank `source`. Migration
`markets.0006` fills blanks only where the instrument exchange maps to one
known writer (`BINANCE` -> `binance`, `KRAKEN` -> `kraken`, `STOOQ` ->
`stooq`, synthetic `AEGIS` rows -> `aegis`). Rows on other exchanges stay
blank because the writer is unknown and guessing would make replay filters
untrustworthy. The backfill does not change OHLCV values or `revision`.
`python manage.py backfill_candle_sources [--dry-run] [--exchange NAME]`
runs the same mapping again. `seed_demo` writes `seed` and the Compose
verification link writes `aegis` so generated rows are never labeled as a
real provider.

## Consequences

- A repeated sync from the same provider is still one upsert and one row.
- Corrections are stored with old and new source, so a quality incident can
  be traced to the provider that supplied the differing values.
- Storage grows only for actual corrections rather than every ingest.
- Future replays can select by source or revision, and the next M1 slice can
  build a deterministic replay on top of the stable ordering and provenance
  already stored here.
