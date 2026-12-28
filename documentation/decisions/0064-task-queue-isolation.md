# 0064 - Task queues isolate the trading loop, backtests and maintenance

## Status

Accepted (M6 - Real-time orchestration).

## Context

All Celery tasks shared the default `celery` queue and a single production
worker. A long market-data sync, a report or a backtest could delay the
60-second paper trading loop, order sync and alert delivery behind it, and
there was no way to give heavy or periodic work a separate resource budget.
Phase 8 lists workload isolation and prioritisation as orchestration tasks.

## Decision

1. **Queues.** `CELERY_TASK_QUEUES` declares three queues: `default`
   (`CELERY_TASK_DEFAULT_QUEUE`), `backtests` and `maintenance`, each with a
   direct exchange and routing key of the same name.

2. **Routes.** `CELERY_TASK_ROUTES` maps tasks to queues:
   - `apps.backtesting.tasks.*` (single, batch and portfolio backtests) to
     `backtests`.
   - Market data sync, repair and cross-checks (`apps.markets.tasks.*`),
     scheduled reports, paper drift and daily equity snapshots, retention,
     audit cleanup, secret-rotation evaluation, backup restore drill,
     scheduled job maintenance, API token expiry reminders, broker
     reconciliation and broker credential rotation to `maintenance`.
   - Everything else stays on `default`: paper order processing, pending
     order fills, strategy-link catch-up and real-time link tasks, broker
     order sync, connection monitoring and link tasks, safety-pause, risk,
     lag and execution-anomaly scans, alert delivery and escalation, the
     Celery heartbeat, service health checks, sandbox run reaping and
     transactional email delivery.

3. **Workers.** `docker-compose.prod.yml` runs one worker per queue:
   `worker` (`-Q default`), `worker-backtests` (`-Q backtests`) and
   `worker-maintenance` (`-Q maintenance --concurrency=2`). The default and
   backtest workers depend on the sandbox runner; maintenance does not. A
   single development worker must consume every queue with
   `-Q default,backtests,maintenance`; README and deployment docs say so.

## Consequences

- A slow sync or backtest cannot stall order processing, safety scans or
  alert delivery, and maintenance work has a bounded concurrency.
- Running a worker without `-Q` leaves `backtests` and `maintenance` tasks
  queued and unprocessed; the docs call this out and the routing tests check
  the Compose commands.
- Prioritisation is at queue granularity through dedicated workers; there is
  no per-task priority inside a queue yet, and backtests still share one
  queue with each other in first-in, first-out order.
- Tests calling task functions directly, or with `CELERY_TASK_ALWAYS_EAGER`,
  are unaffected by routes.
