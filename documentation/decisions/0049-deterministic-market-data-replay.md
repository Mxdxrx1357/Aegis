# 0049 — Deterministic market-data replay

## Status

Accepted (M1 · Establish market-data reliability).

## Context

Stored candles are the input for backtests, quality reports and future
verification work, but until now there was no way to read them as a
reproducible stream. Two readers with the same rows could format decimals,
timestamps and ordering differently, and there was no single digest that
two runs could compare. Phase 1 also calls for an explicit way to detect
missing events over a historical window.

## Decision

1. **Replay is read-only and built from stored rows only.**
   `apps.markets.replay.replay_candles` reads `Candle` for one instrument and
   timeframe, filtered by inclusive `start`/`end` and optional exact
   `source`, ordered by ascending timestamp. It never calls a provider and
   never writes to the database.

2. **Canonical bar format.**
   Each bar is a JSON object with `timestamp`, `open`, `high`, `low`,
   `close`, `volume`, `source` and `revision`.
   - Timestamps are UTC ISO-8601 with a trailing `Z`.
   - Prices and volume are plain decimals without exponents or trailing
     zeros, formatted from the stored values rather than the database scale.
   - Keys are sorted and separators are compact, so each bar has exactly one
     byte representation.

3. **Digest.**
   The replay digest is SHA-256 over the canonical JSON lines joined by
   `"\n"` with no trailing newline. This is exactly what
   `replay_market_data --format jsonl` prints, so a consumer can recompute
   the summary digest from the stream. Identical data produces identical
   bytes regardless of insertion order.

4. **Gaps.**
   Missing bars are counted between consecutive replayed bars only. Fixed
   timeframes divide the timestamp difference by the bar length; weekly bars
   count Mondays and monthly bars count calendar months, including year
   rollover. The range edges are not treated as gaps because the requested
   window may intentionally start mid-history. Summary reports
   `missing_bars`, `gap_count` and up to 100 gap records with
   `after`/`before`/`missing`.

5. **Provenance.**
   Each replayed bar carries the current row's `source` and `revision`.
   Superseded values remain available through `CandleRevision` from ADR 0048;
   replay intentionally emits current state only and does not reconstruct a
   point-in-time history of revisions.

6. **Command.**
   `python manage.py replay_market_data` exposes the service with
   `--instrument` (UUID or `EXCHANGE:SYMBOL`), `--timeframe`, inclusive
   `--start`/`--end`, `--source`, `--format summary|jsonl` and
   `--fail-on-gaps`, which prints its output and then exits non-zero when
   missing bars were found.

## Consequences

- Replays can be compared across runs by digest instead of diffing rows.
- Gaps are surfaced with the same bar-length assumptions used by the quality
  checks, without adding maintenance or alert side effects.
- Revision-level replay and synthetic gap filling remain out of scope; a
  future consumer that needs those can build on the canonical format and
  revision table without changing the stored candles.
