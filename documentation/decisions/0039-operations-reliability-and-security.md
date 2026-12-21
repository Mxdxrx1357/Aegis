# ADR 0039: Operations reliability, realistic fills and account security

## Status

Accepted.

## Context

The paper trading system needed stronger operations, safer fills, more
realistic execution, account security and faster browser tests.

## Decisions

1. **Service heartbeats.** `ServiceHeartbeat` stores one row per service. The
   Celery worker/Beat task writes `celery_worker_beat` and stream discovery
   writes `realtime_stream`. `check_service_health` raises or resolves a
   `service_health` alert in every active workspace and also checks old backtest
   and alert delivery backlog.
2. **Drift alerts.** A scheduled task compares active paper links with their
   matched backtest and stores drift fields on `PaperStrategyLink`. Drift above
   the return or drawdown limit creates a `backtest_drift` alert. Automatic
   pause is off by default (`PAPER_DRIFT_AUTO_PAUSE_ENABLED`).
3. **Data quality repair.** `InstrumentQualityState` can quarantine one
   instrument and timeframe. The paper fill gate checks quarantine first.
   `MarketQualityIncident` records open and resolved incident history. Scheduled
   tasks repair gaps and cross-check stored candles with the second provider.
4. **Second provider.** `KrakenSpotAdapter` reads public Kraken OHLC data over
   HTTP. Binance remains primary. On error the sync task fetches the same window
   from Kraken.
5. **Realistic fills.** Paper accounts store `spread_bps`,
   `fill_delay_seconds` and `volume_limit_pct`. Orders store `stop_price` and
   `not_before`. A volume cap can produce `partially_filled` orders. The pending
   order task handles delayed, stop and partial orders.
6. **Email verification and two-factor login.** Users have `email_verified` and
   TOTP fields. `REQUIRE_EMAIL_VERIFICATION` is off by default. Two-factor login
   returns a short-lived challenge that must be completed at `/auth/2fa/login/`.
   Recovery codes are stored as SHA-256 hashes.
7. **Backtest studies.** `BacktestBatch` groups parameter sweep and walk-forward
   runs. `PortfolioBacktest` runs several strategy legs on one capital base and
   stores the combined curve.
8. **Alert workflow.** Alerts support acknowledge, snooze, assign and one
   escalation event after `escalation_minutes`. Webhooks support generic,
   Slack (`text`) and Discord (`content`) payloads.
9. **Account operations.** Resetting an account removes orders, fills and
   snapshots and restores starting cash. Clone copies settings. Archive stops
   trading and deactivates links. Cash adjustment requires a reason. Bulk
   controls pause or resume accounts and links.
10. **Automation tokens and reports.** API tokens are workspace-scoped, read
    only (safe HTTP methods only), stored as hashes and returned once. Scheduled
    reports send CSV attachments for performance, trades and alerts.
11. **Faster browser tests.** `AEGIS_FAST_PASSWORD_HASHER=1` selects the MD5
    hasher. `prepare_e2e` removes old `e2e-` users and runs `seed_demo`.
