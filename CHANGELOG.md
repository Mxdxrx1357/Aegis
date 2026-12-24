# Changelog

All notable changes to Project Aegis are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Route automatic paper strategy links to a broker connection, so the same
  strategy links on `/paper` can trade a live or paper broker account.
- Server-sent event stream for broker account, positions and orders. The
  `/brokers` page updates live instead of polling every 10 seconds.
- Binance Spot, Interactive Brokers (Client Portal Web API) and MT5 bridge
  broker adapters, plus provider options in the broker form.
- Pre-trade order checks: symbol mapping per connection, broker minimum
  quantity and notional, instrument lot and tick size, buying power and
  trading hours.
- Two-person approval for live broker connections and live strategy links,
  with a risk confirmation and audit records.
- Broker credential key rotation (`AEGIS_BROKER_ENCRYPTION_KEYS` and
  `rotate_broker_credentials`) and rejection of withdrawal or transfer
  permissions on credentials.
- Scheduled broker connection monitoring and reconciliation reports with
  workspace alerts, broker incidents with acknowledge and resolve actions,
  and a legal and compliance review checklist.
- Desktop strategy runner: the desktop app runs strategy code for backtests
  and automatic links in a child process of the bundled backend, with a clean
  environment, timeout and output limit. No Docker install is needed. Set
  `SANDBOX_RUNNER_URL` to use an external runner instead.
- Desktop Help menu item "Check for Updates" reads the latest GitHub release
  and opens its page when a newer version exists (`AEGIS_UPDATE_URL` can
  override the feed).
- Desktop app improvements: an in-process scheduler runs background jobs
  without Redis or Celery, eager task mode handles new candles at once, and
  the Electron shell adds a startup screen, single-instance lock, remembered
  window bounds, native menu, backend log file and safer navigation.
- Broker connections for simulated and Alpaca accounts, encrypted broker
  credentials, account snapshots, a broker order ticket and a `/brokers` page.
  Live mode is guarded by `AEGIS_ALLOW_LIVE_TRADING`.
- Automatic broker strategy links. Active links run on new candles and send
  target-position changes as market orders. The `/brokers` page can add,
  pause, resume and remove links.
- Service heartbeats and `service_health` alerts for Celery worker/Beat, the
  real-time stream and old queue backlog, with a `/system-health/` API.
- Backtest-to-paper drift alerts (`backtest_drift`) with per-link drift fields,
  scheduled checks and optional automatic pause.
- Market data quality incidents and quarantine state, repair/cross-check tasks
  and `GET /instruments/quality/incidents/`.
- Second market data provider (Kraken) with Binance failover and cross-check.
- Realistic paper fills: spread, fill delay, volume limits and partial fills,
  plus stop orders.
- Email verification (optional requirement) and TOTP two-factor login with
  recovery codes.
- Parameter sweeps, walk-forward backtests and multi-leg portfolio backtests.
- Alert acknowledge, snooze, assign and escalation, plus Slack/Discord webhook
  formats.
- Paper account reset, clone, archive, cash adjustment, bulk pause/resume and
  an incident timeline.
- Workspace API tokens with `read` and `write` scopes, and scheduled CSV
  reports by email.
- Faster browser tests with `AEGIS_FAST_PASSWORD_HASHER=1` and the
  `prepare_e2e` management command.
- Alert delivery retries with exponential backoff, failed-delivery view,
  test-send action, UTC quiet hours, severity routing and a scheduled
  delivery worker.
- Market data quality monitor for stale candles, gaps, duplicate bars,
  outliers and clock drift, with a per-market API, an Operations card and a
  paper fill gate.
- Automatic paper safety pauses on daily loss breaches, stale data and
  repeated sandbox failures, plus an account kill switch and resume controls.
- Frontend controls for alert settings, alert deliveries, runner health,
  market data quality, portfolio limits and exposures, link performance and
  matching backtest comparison, and account pause/resume.
- Playwright browser tests and backend tests for the new operations and paper
  controls.
- Scheduled Production verification workflow that runs the live Binance stream
  test and the production Compose worker-to-sandbox paper link check, plus the
  `verify_compose_paper_link` management command.
- Per-link paper performance endpoint with fees, slippage cost, drawdown and a
  side-by-side comparison against the matching completed backtest.
- Dedicated sandbox runner service with a narrow token-protected HTTP API,
  workspace and global concurrency quotas, per-minute rate quotas and run
  auditing. Only the runner service mounts the Docker socket.
- Workspace alert email and webhook delivery with per-event deduplication,
  resolve notices, delivery records and a notification settings API.
- Workspace portfolio limits for gross exposure, net exposure, instrument
  exposure, account allocation, link allocation and daily loss, with a
  portfolio limits and exposures API.
- Real-time Binance kline stream worker (`run_realtime_paper_stream`) that
  stores closed candles and triggers automatic paper strategy links, and
  reconnects at once when the active stream list changes.
- Opt-in live Binance stream integration test
  (`AEGIS_TEST_REALTIME=1`, `tests.test_realtime_integration`).
- Workspace alerts for strategy link failures and risk limit blocks, an audit
  log API and an `/operations` dashboard page.
- Full production Compose stack (`docker-compose.prod.yml`), worker image with
  the Docker CLI, production env example and expanded deployment guide.
- Password reset by email with single-use tokens and a `/reset-password` page.
- Demo seeding command `python manage.py seed_demo` with a user, workspace,
  candles, strategy, paper account and strategy link.
- GitHub Actions CI pipeline for backend checks and tests plus frontend
  typecheck and build.
- Fast password hasher while tests run, including under `python -m pytest`.
- Playwright browser tests for signup, workspace and strategy creation, paper
  orders with the kill switch, and viewing a backtest, wired into CI.
- Short positions in paper trading with updated risk limits, position
  snapshots, automatic link targets and UI text.
- Paper account equity history chart and a slippage field on `/paper`.
- UI forms for signup, workspace creation and strategy creation.
- Health endpoint `GET /healthz/`.
- Backend and frontend Dockerfiles, `.env.example` and deployment guide.
- Negative workspace security tests.
- `LICENSE`, `CONTRIBUTING.md`, issue templates and pull request template.

## Earlier milestones

- Background backtests through Celery with safe queue failure handling.
- Paper account risk limits and a workspace kill switch.
- Reliable automatic paper trading with retries, catch-up, stale claims and
  idempotent orders.
- Hardened Docker strategy sandbox with per-workspace concurrency slots.
- Market data ingestion, Binance Spot adapter and scheduled sync.
- Backtesting engine, paper trading accounts, orders and fills.
- Next.js dashboard for strategies, backtests and paper trading.
- Workspace tenancy, authentication, roles and audit log.
