# ADR 0002 — Market data schema

- Status: Accepted
- Date: 2026-12-16

## Context

Every module depends on the instrument registry and historical OHLCV data. A
poor schema becomes expensive once years of data accumulate. The schema must
represent crypto, equities, forex, ETFs and indices without hiding their
differences.

## Decision

- `Instrument` has a UUID primary key and is unique on
  `(market, exchange, symbol)`. Market conventions are explicit columns:
  `tick_size`, `lot_size`, `contract_size`, `timezone`. Venue extras go in a
  JSON `metadata` column.
- `Candle` has a big-integer primary key for compact, append-heavy storage.
- Prices are `Decimal(28,10)`; volumes and contract sizes are
  `Decimal(36,12)`.
- `Candle` is unique on `(instrument, timeframe, timestamp)` and has database
  check constraints for OHLC validity and non-negative volume.
- Candles are shared market data, not workspace-scoped. Licensing restrictions
  are enforced at the API and ingestion layer, not by copying rows per tenant.
- Deleting an instrument with candles is protected.
- Partitioning and TimescaleDB are deferred until measurements justify them.

## Consequences

- Impossible bars cannot enter the database from any code path.
- Ingestion must upsert on the unique key and must handle gaps, sessions and
  corporate actions itself.
- Changing an instrument's identity fields is safe only before candles exist;
  later corrections need a deliberate data migration.
