# ADR 0006: Scheduled Market Data Sync

## Status

Accepted (milestone 4).

## Context

ADR 0005 added `BinanceSpotAdapter`, but ingestion was still a manual call.
Tracked instruments need fresh candles without a user request. The stack
already has Celery and Redis (ADR 0001). The sync must be safe to repeat,
must keep one copy of each bar, and must not let one bad instrument stop the
whole run. Tests must run without a broker or a network connection.

## Decision

1. **Celery app in `config/celery.py`.**
   - The app reads Django settings with the `CELERY_` prefix.
   - `config/__init__.py` imports the app, so the worker and Beat find it with
     `celery -A config worker` and `celery -A config beat`.
   - The broker URL comes from `CELERY_BROKER_URL`, default
     `redis://127.0.0.1:6379/0`. Results are not stored
     (`ignore_result=True`); this task reports through its return value and
     logs.

2. **Beat schedule.**
   - `CELERY_BEAT_SCHEDULE` runs
     `apps.markets.tasks.sync_binance_candles` every 15 minutes (900 seconds).
   - The task name and period live in Django settings so tests can check them.

3. **Tracked instruments.**
   - An instrument is tracked when `is_active` is true and `exchange` is
     `BINANCE` (case-insensitive). Instruments on other exchanges stay out of
     this Binance-only task. They get their own task when their provider
     adapter exists.

4. **Recent-window refetch, not a full history download.**
   - Each run fetches the timeframes in `MARKET_DATA_SYNC_TIMEFRAMES`
     (default `1h` and `1d`) from `floor(now - lookback)` to `floor(now)` on
     the timeframe grid. The lookback is `MARKET_DATA_SYNC_LOOKBACK`
     (default 2 days).
   - `floor_to_timeframe` in `apps.markets.ingestion` rounds a time down to
     the same grid that `is_aligned` checks.
   - A longer window rewrites recent bars. The upsert on
     `(instrument, timeframe, timestamp)` makes a repeated run safe and heals
     short gaps in the recent window. The current, still-open bar may be
     stored and is updated by the next run.

5. **Failure handling.**
   - A `MarketDataProviderError` for one instrument and timeframe is logged
     and added to the summary `failed` list. The sync continues with the
     other instruments.
   - Rejected rows are counted in the summary and logged with a warning.
   - The task summary has `inserted`, `updated`, `rejected` and `failed`.

6. **Tests.**
   - Tests call the task function and `sync_tracked_binance_candles` directly
     with a fake adapter. They need no broker and no network. One test checks
     the Beat schedule entry against the registered task.

## Consequences

- Local development needs Redis, a worker and Beat:
  `celery -A config worker -l info` and `celery -A config beat -l info`.
  On Windows add `-P solo` to the worker command.
- Initial history for a new instrument is still a manual backfill with
  `ingest_from_adapter`. The scheduled task only keeps recent bars current.
- Gaps older than the lookback, stale-feed alerts, corporate actions and
  exchange sessions still need work.
- Other provider adapters add their own task and Beat entry. The sync service
  stays provider-independent through the `MarketDataAdapter` interface.
