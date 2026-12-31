# Project Aegis

**Multi-market algorithmic trading and market intelligence platform.**

Aegis is infrastructure for many independent trading strategies. It provides
shared market data, sandboxed strategy execution, historical backtesting and
reliable paper trading inside workspace-scoped teams. It is not a single
trading algorithm.

[![CI](https://github.com/Mxdxrx1357/Aegis/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Mxdxrx1357/Aegis/actions/workflows/ci.yml?query=branch%3Amain)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2+-092E20?logo=django&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-sandbox-2496ED?logo=docker&logoColor=white)

> **Status:** feature-complete. Paper trading is the default. Broker
> connections support simulated accounts, Alpaca paper accounts and Alpaca
> live accounts behind a server flag. Turning on real-money trading is an
> operator decision: it needs two-person approval, a passing
> `live_trading_preflight --strict` and the sign-off tracked in
> `documentation/compliance/broker-trading-review.md`.

## Table of contents

- [Why Aegis](#why-aegis)
- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Testing](#testing)
- [API overview](#api-overview)
- [Project structure](#project-structure)
- [Documentation](#documentation)
- [Roadmap](#roadmap)
- [Safety and limitations](#safety-and-limitations)

## Why Aegis

Most trading projects mix strategy code, market data and order handling in one
process. Aegis separates them:

- **Market data is shared.** Instruments and candles belong to the platform,
  not to one team. Crypto, equities, forex, ETFs and indices have explicit
  market conventions instead of a single "one size fits all" model.
- **Strategy code is untrusted by default.** User Python never runs inside
  Django, Celery or tests. It runs in a hardened Docker sandbox with no
  network, a read-only filesystem and resource limits.
- **Money is exact.** Prices, cash and quantities use `Decimal`. Only
  numerical analytics and metrics use `float64`.
- **Paper trading is reliable.** Failed bars retry safely, missed candles are
  caught up after downtime, and every automatic order is unique per strategy
  link and candle.

## Features

### Accounts, workspaces and audit

- Email-based authentication with secure session cookies and rate limits.
- Self-service password reset by email with single-use tokens.
- Workspace tenancy with owner, admin, member and viewer roles.
- Transactional email outbox for verification, password reset and workspace
  invitation messages. Emails send immediately, and failed SMTP attempts retry
  with exponential backoff from a Celery Beat task.
- Every workspace resource is filtered by the caller's workspace.
- Append-only audit log for important events, such as `backtest.completed`
  and `paper_order.filled`, shown on the `/operations` page. Entries form a
  per-workspace SHA-256 hash chain anchored outside the log table;
  `python manage.py verify_audit_chain` reports modified, missing or
  truncated entries and exits non-zero on any issue.
- Workspace alerts for strategy link failures and risk limit blocks, with a
  resolve action and automatic resolution after the next successful link run.
- Alert email delivery to workspace owners and admins and optional webhook
  delivery per workspace. Delivery rows deduplicate repeated open notices and
  send one resolve notice per alert. Failed deliveries retry with backoff.
  Quiet hours defer info and warning alerts, severity routing filters each
  channel, and owners or admins can send a test alert.

### Market data

- Provider-independent instrument registry and historical OHLCV candles.
- Candles are unique on `(instrument, timeframe, timestamp)`.
- Source provenance and data revisions: every candle stores the writing
  `source` and a `revision` number. When a re-delivery changes OHLCV values,
  the superseded values are kept in `CandleRevision` with their source and
  the replacement source. Identical redelivery creates no history row.
- Binance Spot adapter for public klines, tested against saved fixtures.
- Provider registry with capability metadata: each adapter declares the
  markets, timeframes and exchanges it serves and registers under its
  `provider_name` with a priority and failover opt-in. Crypto and equities
  sync, quality repair and the provider cross-check select adapters through
  the registry; failover tries every capable provider in priority order and
  skips requests a provider does not support. `MARKET_DATA_CRYPTO_PROVIDER`
  and `MARKET_DATA_EQUITIES_PROVIDER` set the primary, and
  `register_provider` adds another provider without editing tasks.
- One market-data adapter contract (`apps.markets.ingestion.MarketDataAdapter`,
  re-exported from `apps.markets.adapters`): every shipped adapter (Binance,
  Kraken, Yahoo Finance, Stooq and the CSV reader) returns validated,
  timezone-aware UTC `CandleRecord` rows oldest first inside the requested
  window, drops rows
  the provider sends outside it, labels rows with `provider_name`, and raises
  `ValueError` for unsupported requests and `MarketDataProviderError` for
  provider failures. A shared conformance suite checks each adapter against
  the same contract with in-memory payloads.
- Scheduled Celery Beat sync for the latest `1h` and `1d` candles.
- Real-time Binance kline websocket stream for closed candles used by active
  paper links, with automatic reconnect, subscription refresh and immediate
  reconnect when the active stream list changes.
- Scheduled provider drift check: every six hours each registered provider
  is probed with a tiny recent window and the answer is validated against
  the adapter contract. A failing provider (error, empty or drifted payload,
  wrong `provider_name`) raises a service health alert in every active
  workspace and a clean probe resolves it.
- Candle quality monitor: stale candles, gaps, duplicate bars, price
  outliers and clock drift. A per-market status API and the Operations card
  show each market. Paper fills are blocked when recent data is not clean.
- A public `/healthz/` endpoint for deployments.

### Quantitative research engine

- Pure Python package (`apps.analytics`) with no Django models or database
  access.
- Returns, descriptive statistics, indicators (`sma`, `ema`, `rsi`, `macd`,
  `bollinger_bands`) and risk metrics (`max_drawdown`, `sharpe_ratio`,
  `sortino_ratio`, `calmar_ratio`).
- Shared execution assumptions (`ExecutionAssumptions`, timeframe calendars)
  used by every simulation model.
- Vectorized research engine (`simulate_positions`, `explore_parameters`):
  runs target-position signals on open/close arrays in float64, matches the
  bar-by-bar backtest rules for fees and slippage without participation caps,
  market impact or limit orders, and evaluates many parameter combinations in
  one pass.
- Event-driven simulation engine (`apps.backtesting.event_engine`):
  `simulate_events` turns signals into orders with an explicit lifecycle,
  partial fills, rejections, resting/expiring limit orders, market impact,
  portfolio snapshots and a deterministic sequence-numbered event log that
  `replay_fills` can replay. Baseline market orders match the bar engine.

### Strategies and sandbox

- Named strategies with immutable versions (code, parameters, description).
- Strategy versions run in a dedicated Docker image with only the Python
  standard library.
- Sandbox hardening: `--network none`, read-only root, 16 MB `/tmp` tmpfs,
  `--cap-drop ALL`, `no-new-privileges`, seccomp profile, memory/CPU/process
  limits, wall-clock timeout and a pinned base image digest.
- Concurrency slots per workspace (`SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE`,
  default 2). There is no host fallback.
- Dedicated sandbox runner service in the Compose stack. Only this service
  mounts the Docker socket. It exposes a narrow token-protected HTTP API,
  enforces workspace, rate and global quotas and audits every run.
- Every recorded run is attributed to its strategy version and trigger
  (`api`, `paper`, `broker`, `backtest`). `GET .../versions/{id}/runs/`
  lists a version's recent runs, and `/metrics/` reports
  `aegis_sandbox_runs_running` and `aegis_sandbox_runs_24h{status=...}`.
- Stateful strategies can keep a small JSON state per version across live
  runs (`paper`, `broker`, `schedule`). Declare
  `generate_signals(prices, parameters, state)` and return
  `{"signals": [...], "state": {...}}` (max 4096 bytes); manual runs and
  backtests stay isolated. `GET/DELETE .../versions/{id}/state/` reads or
  resets the state, and a reset is audited as `strategy_state.reset`.
- Stale run recovery every minute: `running` records left by a crashed
  runner are failed with an `expired` audit marker and expired concurrency
  slots are deleted, so run history, health and metrics stay truthful.

### Backtesting

- Target-position signals (-1 short, 0 flat, 1 long) execute at the next bar's
  open with fees and slippage.
- Metrics: total and annualised return, volatility, max drawdown, Sharpe,
  Sortino, Calmar, buy-and-hold return, win rate, exposure and turnover.
  Stores the equity curve and trades.
- Selectable engine per run: `engine: "bar"` (default) or `"event"`.
  Event runs persist the order lifecycle log (`order_events`), fills with
  order ids and per-bar portfolio snapshots (`portfolio`), support
  `order_time_to_live_bars`, and are re-verified with the same engine.
  Sweeps and walk-forward studies accept the same options.
- Trade list download as CSV.
- Background execution through Celery. `POST .../backtests/` validates the
  request, stores a `pending` run and returns `202`; the worker stores the
  result. If the queue is down, the run is stored as failed and the API
  returns `503`.
- Research experiment registry with pre-registration and batch studies:
  `POST .../backtests/experiments/` pins a completed run or a whole sweep /
  walk-forward batch under a deterministic fingerprint of its definition
  (strategy version, instrument, window, execution settings, parameters,
  engine version and candle data hash; for a batch, its parameters and every
  planned run), so registering the same run or an equivalent rerun returns the
  existing record. `POST .../experiments/pre-register/` pins a planned
  backtest and hypothesis before any run exists; a completed run attaches to
  it only when its fingerprint matches, and `POST .../experiments/{id}/attach/`
  does the same explicitly. Sweeps and walk-forward studies are pinned as
  batch-level experiments automatically while their runs are still pending.
  `GET .../experiments/{id}/` returns the readable definition, state and
  metrics snapshot, and `POST .../experiments/{id}/verify/` reruns the pinned
  backtest (or every completed run in a batch) and reports whether the result
  reproduces or the data, engine version, definition or stored result changed.
- Experiment archival and retention: `GET .../experiments/{id}/export/`
  downloads a self-contained JSON bundle (definition, fingerprint, data hash,
  metrics snapshot, each pinned run and the latest verification report) or
  the runs as CSV with `?format=csv`; a SHA-256 checksum in the body and the
  `X-Aegis-Bundle-Checksum` header detects edits, and every export is audited.
  `python manage.py export_experiment <id> [--format json|csv] [--output PATH]
  [--verify]` exports from a shell. `BACKTEST_RUN_RETENTION_DAYS` and
  `EXPERIMENT_RETENTION_DAYS` (both `0` by default, meaning keep forever) let
  the scheduled retention pass prune old terminal runs and experiments; runs
  pinned by an experiment or pinned batch are protected, and pruning is
  audited per workspace.
- Reproducibility in the UI and a stored verification history: the backtests
  page lists workspace experiments with a badge (`Not verified`,
  `Reproducible` or `Drift detected`) from the newest stored report, shows the
  definition details, metrics snapshot and export links, runs `Rerun and
  verify`, and renders the full history table (time, changed fields, data /
  engine flags, verifier, reason). Every verification is stored as an
  `ExperimentVerification` row and listed newest first by
  `GET .../experiments/{id}/verifications/`; experiment payloads include
  `last_verification`.

### Paper trading

- Virtual accounts with market, limit and stop orders, fills, long and short
  positions and equity.
- Fees and optional slippage on market fills, matching backtest costs more
  closely. Limit orders fill at their limit price.
- Simulated order lifecycle: every order records ordered `events`
  (`created`, `validated`, `submitted`, `acknowledged`, partial or
  full fills, `rejected`, `cancelled`, `expired`). Terminal orders
  cannot change, the unfilled remainder of a partial fill can be cancelled,
  and an optional `expires_at` expires open orders automatically. Replays
  with the same `client_order_id` never duplicate fills or events.
- Append-only cash ledger: every opening deposit, trade settlement and
  manual adjustment on an account is recorded in order with its signed
  amount, fee, resulting balance and optional order, fill and reason.
  `GET .../ledger/` lists the entries.
- Account reconciliation derives cash from the cash ledger, compares it with
  stored cash and checks each order's fills, status and event log. Healthy
  open and terminal orders are counted, not flagged, and defects are returned
  per order in `order_issues` and per ledger entry in `ledger_issues` with
  categories in `issues`. `python manage.py verify_integrity` runs the same
  reconciliation over every paper account (optionally filtered by
  `--workspace` or `--account`, with `--json` output) and exits non-zero when
  any account has issues.
- Daily equity snapshots, shown as a chart in Extra options → Account details
  on `/paper` and served by a history endpoint.
- Terminal layout on `/paper`: the page opens on a live candlestick chart
  (volume, zoom, pan, crosshair), a compact order ticket and Positions/Orders
  tabs. The chart polls the newest bars every 15 seconds while the tab is
  visible and shows a Live/Reconnecting status; `refresh=true` on the candles
  endpoint pulls the newest closed bars from the configured provider first
  (throttled per instrument and timeframe, with the outcome in the
  `X-Aegis-Candle-Status` header). Every advanced panel - equity history,
  portfolio limits, kill switches, paper accounts, strategy links, link
  performance, rebalance simulation, cash reconciliation and account tools -
  lives in the searchable "Extra options" drawer. The chart marks the position
  entry, the last close and resting orders; TP and SL lines come from resting
  exit orders (a sell limit above a long entry is a take-profit, a sell stop
  below it is a stop-loss; buy orders are reversed for shorts) rather than a
  linked OCO pair, so cancelling the order removes the line.
- Optional per-account risk limits: maximum order value, maximum
  position value per instrument, a daily loss limit from UTC day-start
  equity and a maximum drawdown percentage from a flow-adjusted equity
  high-water mark (deposits and withdrawals do not count as drawdown).
  Orders that increase risk in either direction are blocked; orders that
  reduce or close a position still work. Account detail returns the peak
  equity, current drawdown and whether the drawdown limit is reached.
- Workspace portfolio limits across all paper accounts and strategy links:
  gross exposure, net exposure, instrument exposure, account allocation, link
  allocation and daily loss. Orders that reduce or close a position still pass.
- Risk-decision audit trail: every account, strategy-link and portfolio limit
  evaluation at order placement and fill is recorded as an `allowed` or
  `blocked` decision with structured reasons and a snapshot of the limits
  and exposures checked. Pending fills re-check the order's link limits, and
  `GET .../paper/risk-decisions/` lists decisions with filters.
- Execution anomaly detection: a scheduled scan checks recent fills and
  orders for future or pre-order fills, fills after an order closed, wrong
  limit prices, fee mismatches, overfills and incomplete fills. New defects
  are recorded in an append-only log, raise a critical `execution_anomaly`
  alert and pause the offending strategy link until manually resumed;
  `GET .../paper/execution-anomalies/` lists them with filters.
- Task queues: Celery tasks are routed to `default` (paper trading loop,
  order sync, alert delivery, safety scans), `backtests` and `maintenance`
  (market data sync, drift, retention, reports, housekeeping). Production
  Compose runs a worker per queue so heavy jobs cannot delay order
  processing; a single development worker uses
  `-Q default,backtests,maintenance`.
- Graceful shutdown: the real-time stream closes its websocket cleanly on
  SIGTERM/SIGINT, the sandbox runner stops accepting requests and waits for
  in-flight runs, and Celery workers finish the task they are running while
  `CELERY_WORKER_PREFETCH_MULTIPLIER=1` keeps them from hoarding queued work.
- Scheduled job ledger: every periodic Celery task runs under a lease
  recorded in `ScheduledJobRun`, with one running attempt per job, worker
  host, heartbeat, exponential retry backoff and a dead-letter state after
  repeated failures. A per-minute maintenance task abandons leases left by
  crashed workers, raises a service-health alert for dead-lettered jobs and
  resolves it when an owner or admin acknowledges the job via
  `POST .../scheduled-jobs/{job_name}/acknowledge/`. Service health includes
  per-job status and recent runs. `/metrics/` reports market-data feed lag
  per exchange and timeframe, open quality incidents per reason, service
  heartbeat age and the real-time stream's stream, connection-attempt and
  late/duplicate/delayed event counters. Paper trading exposes order counts
  by status, risk decisions by stage and outcome over 24 hours, filled orders
  with their mean time to fill, and execution anomalies over 24 hours. The
  web process reports its own CPU seconds, live thread count and resident
  memory.
- Autonomous paper status: `GET .../paper/operations/status/` returns one
  read-only snapshot for operators - overall `ok`, `degraded` or `halted`
  state, coded issues (intentional pauses as warnings, protective halts,
  dead-lettered or overdue paper jobs and open critical alerts as critical),
  account pause reasons, link lag and errors, open orders, open alerts, the
  paper scheduled jobs and reconciliation state. It never writes or raises
  alerts.
- Paper incident timeline: `GET .../paper/incidents/` merges safety-pause,
  data-quality, link-failure, backtest-drift, risk-limit and
  execution-anomaly alerts with paper audit events, newest first. Filtering
  by `account_id` covers the account's own alerts, its links' alerts and
  alerts on its orders; `link_id` covers the link's alerts and its orders'
  alerts, including the matching order audit rows.
- Per-link paper performance from the link's own fills, including fees,
  slippage cost, total return, turnover and max drawdown. A performance
  endpoint compares it side by side with the matching completed backtest.
- Workspace kill switch that pauses all automatic strategy links at once. On
  resume, links start from the newest stored candle.
- Per-account kill switch and automatic safety pauses for accounts on daily
  loss or drawdown breaches and for links on stale data or repeated sandbox
  failures. These safety pauses auto-resume once their cause clears (next
  UTC day, recovered drawdown or a raised limit, healthy data, or a cooldown
  for repeated failures); backtest drift pauses and manual kill switches
  stay manual.
- Paper fills are blocked when recent candle quality is not clean.
- Automatic strategy links: when a closed candle arrives from the real-time
  Binance stream (or catch-up finds missed candles), the linked version runs
  in the sandbox and places a market order.
- Workspace alerts for link failures and risk limit blocks, resolved
  automatically on the next successful run or manually on `/operations`.
- Reliable processing: safe retries up to 3 attempts per bar, skipped input
  errors, retries for concurrency failures, stale-claim recovery and a
  per-minute catch-up task.
- Idempotent orders: each automatic order is unique per link and candle. A
  partial unique constraint prevents duplicate orders from retries or
  duplicate tasks.

### Brokers and live trading

- Broker connections for simulated, Alpaca, Binance Spot, Interactive Brokers
  and MT5 bridge accounts. Credentials are encrypted with Fernet and never
  returned by the API.
- Automatic strategy links route to broker connections from `/brokers` or from
  `/paper` with the **Broker connection** execution route. The worker sends
  target-position changes as market orders on new candles.
- Live positions, account snapshot and orders stream to the page over
  server-sent events (`GET .../brokers/{connection_id}/stream/`) instead of
  polling.
- Pre-trade checks: symbol mapping per connection, broker minimum quantity and
  notional, instrument lot and tick sizes, buying power and trading hours.
- Live mode needs two-person approval: a connection request and an approval by
  a second workspace owner or admin who confirms the risk terms.
- Read-only live-trading readiness preflight:
  `python manage.py live_trading_preflight` (add `--json` or `--strict`)
  checks the server safety gates (live flag, dry run, encryption key,
  approval requirements), lists any warnings and runs the promotion checklist
  for every live broker connection, including whether stored credentials
  decrypt with the active key. It changes nothing, contacts no broker and
  never prints credential values; the default server is reported as
  paper-only.
- Credential key rotation with `AEGIS_BROKER_ENCRYPTION_KEYS` and
  `python manage.py rotate_broker_credentials`. Withdrawal or transfer
  permission on credentials is rejected.
- Broker order idempotency with an optional `client_order_id`, plus
  deterministic order keys for automatic broker strategy links. Retries return
  the original order instead of sending a second live order.
- Open broker order sync. The **Sync open orders** button on `/brokers` and
  `POST /api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/sync/`
  refresh pending and submitted orders from the provider and store fills,
  cancellations and status changes. A scheduled task does this every minute,
  and reconciliation syncs open orders before it compares positions.
- Workspace live broker kill switch at
  `GET/POST /api/v1/workspaces/{workspace_id}/brokers/kill-switch/`. Pausing
  blocks new live broker orders and cancels all open broker orders in the
  workspace. Paper connections keep working. Failed cancellations are listed
  so operators can retry or cancel the order directly.
- SSO domain discovery at `GET /api/v1/auth/sso/discover/?email=...` returns
  the active workspace providers for the email domain. The sign-in page has a
  **Find single sign-on for my email** button that selects the right workspace.
- Workspace member management. Owners and admins can invite members by email
  from `/operations`, change roles and remove members. Pending invitations
  can be resent or revoked. Invited users accept at `/accept-invite?token=...`
  after signing in with the invited email. The browser keeps the invitation
  token through sign-in or sign-up and returns to the accept page. The API
  refuses to remove or demote the last workspace owner.
- Password change for signed-in users at
  `POST /api/v1/auth/password/change/` and **Change password** on the Account
  security panel. The current password is required and the session stays
  signed in.
- API token expiry reminders. A scheduled task emails workspace owners once
  when a token expires within `AEGIS_API_TOKEN_EXPIRY_REMINDER_DAYS` (default
  7 days). Changing the expiry resets the reminder.
- Scheduled connection monitoring and reconciliation reports, workspace alerts
  and incidents with acknowledge and resolve actions.
- Legal and compliance checklist in
  `documentation/compliance/broker-trading-review.md`.

### Dashboard

- Next.js App Router dashboard with these pages. Each page keeps its everyday
  flow on screen in plain language and puts the rest in a searchable
  **Extra options** drawer opened from the page header:
  - `/` — three steps: pick a strategy, choose a version, try it with sample
    prices. Creating workspaces, strategies and versions, code, approval
    requests and comments are in Extra options.
  - `/backtests` — set up a backtest, pick a run, and read its metrics, equity
    curve and trades. Costs, data quality, sweeps and walk-forward, portfolio
    backtests, experiments, comparison, corporate actions, verification and
    comments are in Extra options.
  - `/paper` — live candlestick chart, order ticket, positions, orders, fills
    and account history first; equity history, risk limits, kill switch,
    account safety pause, strategy links, workspace portfolio limits and
    exposures, per-link performance and account details are in Extra options.
  - `/brokers` — the active account, order ticket and orders first. The kill
    switch, connections, adding a connection, account tools, symbol map,
    reconciliation, strategy links and live readiness are in Extra options.
  - `/operations` — open alerts and system status first. Account security
    (password change, 2FA setup and disable), alert settings and test send,
    alert deliveries, runner health, market data quality, audit log, usage,
    service health, alert actions, market data incident triage, workspace
    members and invitations, single sign-on, API token controls and scheduled
    reports are in Extra options.
  - `/reset-password` — request a reset link and set a new password
  - `/verify-email` — verify an email address from a link
- The Next.js server proxies `/api/v1/*` to Django, so the session cookie works
  without CORS.

## Architecture

A modular monolith with independently scalable workers:

```
Next.js dashboard ──HTTP──► Django + DRF ──► PostgreSQL
                                │
                                ├──► Redis (broker)
                                │
                                ├──► Celery worker + Beat
                                │       ├── market data sync
                                │       ├── backtest jobs
                                │       ├── paper order processing
                                │       └── strategy link catch-up
                                │
                                └──► Real-time paper stream
                                        └── closed Binance candles
                                               │
                                               └──► Celery task ──► Docker sandbox
                                                                    (untrusted strategy code)
```

| App | Responsibility |
| --- | --- |
| `accounts` | Custom user, authentication and sessions |
| `workspaces` | Tenancy, membership, roles, audit log and alerts |
| `markets` | Instruments, candles, adapters and ingestion |
| `analytics` | Pure quantitative research library |
| `strategies` | Strategy metadata, versions, runner, sandbox and runner service |
| `backtesting` | Backtest runs, simulation, metrics and reports |
| `paper_trading` | Accounts, orders, fills, risk limits, portfolio limits, links and performance |
| `brokers` | Broker connections, adapters, orders, strategy links and account snapshots |
| `mailer` | Transactional email outbox with delivery retries |

Dependency rules: lower-level apps never import higher-level apps. `analytics`
never imports trading apps or Django models. Apps call service functions
instead of writing to each other's models directly.

## Tech stack

| Layer | Tools |
| --- | --- |
| Backend | Python 3.12+, Django, Django REST Framework |
| Data | PostgreSQL (SQLite for local tests), Redis |
| Workers | Celery, Celery Beat, real-time Binance stream |
| Quant | NumPy, Pandas, SciPy |
| Frontend | Next.js, React, TypeScript |
| Desktop | Electron shell with a bundled Django backend on Waitress and an in-process task scheduler (Windows `.exe`) |
| Sandbox | Docker with a pinned Python base image |
| Tests | Django test runner, pytest, pytest-django |

## Quick start

You can run Aegis as a web app (Next.js + Django) or as a Windows desktop app
(`.exe`) that starts its own bundled backend.

### Run the web app

#### Prerequisites

- Python 3.12+
- [Bun](https://bun.sh/) or Node.js 20+ for the frontend
- Docker Desktop (optional, for the web stack strategy sandbox; the desktop app runs strategies without it)
- Redis (optional, needed for Celery workers and background jobs)

### 1. Clone and set up the backend

```bash
git clone https://github.com/Mxdxrx1357/Aegis.git
cd Aegis

python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

cd backend
python manage.py migrate
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

By default the backend uses SQLite (`backend/db.sqlite3`), so you can try the
API without any services.

To run backtests on this single-machine setup without Redis, Celery or Docker,
start the backend with two extra environment variables:

```bash
# PowerShell: $env:AEGIS_CELERY_TASK_ALWAYS_EAGER="true"; $env:AEGIS_SANDBOX_LOCAL="true"
export AEGIS_CELERY_TASK_ALWAYS_EAGER=true
export AEGIS_SANDBOX_LOCAL=true
python manage.py runserver 127.0.0.1:8000
```

Backtests then run inside the request instead of on a worker, and strategy code
runs in a local child process (`LocalProcessSandboxRunner`) instead of the
Docker sandbox. Long backtests block that request, so keep the worker setup
below for anything but local use. The backtest form fills its date range from
the candles that are actually stored for the chosen instrument and timeframe,
and a "Use available range" button restores that range after manual edits.

#### 2. Start the frontend

In a second terminal:

```bash
cd frontend
bun install
bun run dev
```

Open <http://127.0.0.1:3000>. Create an account, then create a workspace. The
frontend forwards `/api/v1/*` to `http://127.0.0.1:8000`.

To fill the dashboard with sample data in one step, run from `backend/`:

```bash
python manage.py seed_demo
```

The command is safe to run more than once. It creates the user
`demo@aegis.test` with password `Vault-9-River-2026!`, a `Demo Desk`
workspace, candle history for eight crypto pairs (BTCUSDT, ETHUSDT, BNBUSDT,
SOLUSDT, XRPUSDT, ADAUSDT, DOGEUSDT, LTCUSDT) and nine US stocks and ETFs
(AAPL, MSFT, NVDA, TSLA, AMZN, GOOGL, META, SPY, QQQ), a `Momentum`
strategy, a `Paper Desk` account with orders, equity snapshots and a strategy
link, plus one completed backtest. Crypto pairs get hourly and daily candles
from Binance; stocks and ETFs get the daily candles the equities providers
can serve. Pass `--synthetic` to generate candles offline instead. Use
`--email`, `--password` and `--workspace` to change the defaults.

#### 3. Optional: PostgreSQL and Redis

```bash
docker compose up -d postgres redis

cd backend
export POSTGRES_DB=aegis POSTGRES_USER=aegis POSTGRES_PASSWORD=aegis
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=5432
python manage.py migrate
```

#### 4. Optional: build the strategy sandbox image

Real strategy runs and backtests need this image. Build it from the repository
root:

```bash
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
```

Rebuild the image after pulling changes under `infrastructure/docker/sandbox/`,
including the strategy state support in ADR 0051.

#### 5. Optional: run Celery worker, Beat and the real-time stream

Background backtests, automatic paper trading, catch-up, market data sync and
real-time candles need Redis, a worker, Beat and the stream worker. From
`backend/` with the virtualenv active:

```bash
celery -A config worker -l info -Q default,backtests,maintenance  # Windows: add -P solo
celery -A config beat -l info
python manage.py run_realtime_paper_stream
```

Tasks are routed to three queues: `default` for the paper trading loop,
order sync, alert delivery and safety scans; `backtests` for backtest runs;
and `maintenance` for market data sync, drift, retention, reports and other
housekeeping. A single worker must consume all three queues as above; in
production each queue has its own worker service so heavy jobs cannot delay
the trading loop.

The stream worker stores every closed kline idempotently and classifies
anomalies for monitoring: a bar older than the newest stored bar is
out-of-order, an identical redelivery is a duplicate, and a bar arriving more
than two bar lengths after its start is delayed. The running counts
(`late_events`, `duplicate_events`, `delayed_events`) are part of the
`realtime_stream` service heartbeat detail shown by system health.

For a full production-style stack with PostgreSQL, Redis, worker, Beat,
real-time stream and frontend, see
[documentation/deployment.md](documentation/deployment.md) and
`docker-compose.prod.yml`.

#### 6. Optional: verify the sandbox end to end

From the repository root with the virtualenv active and Docker running:

```bash
python scripts/verify_sandbox_backtest.py
```

The script builds the image, creates a small verification workspace, runs one
backtest through the sandbox and prints the result. It exits with code 1 on
failure.

### Run the desktop app (.exe)

The desktop build bundles the Django backend and the exported frontend into
one Windows executable. It does not need a separate server, Python or Node.js.

Run these steps from the repository root in Git Bash on Windows. Install the
build tools first:

```bash
python -m pip install -r requirements.txt pyinstaller
cd frontend && bun install --frozen-lockfile && cd ..
```

Build the packaged backend, then the Electron app:

```bash
# 1. Build the desktop backend (bundles the exported frontend)
cd frontend
AEGIS_STATIC_EXPORT=1 bun run build
cd ../backend
pyinstaller --noconfirm --clean --onefile --name aegis-backend \
  --collect-all celery --collect-all kombu --collect-all waitress \
  --add-data "../frontend/out;frontend_out" \
  --add-data "../infrastructure/docker/sandbox/harness.py;." \
  --add-data "apps;apps" --paths . desktop_entry.py

# 2. Build the Windows installer
cd ../desktop
npm ci
npm run build
```

The build writes the Windows installer `desktop/dist/Aegis Setup 0.1.0.exe`.
Run it to install and start the app. At startup, Electron picks a free
localhost port and passes it to the backend. The backend runs with Waitress
on `127.0.0.1`, and Electron shows a startup screen until the health check
passes. The backend uses a SQLite database in
`%LOCALAPPDATA%\\Aegis\\aegis.sqlite3`. It runs Celery Beat tasks in a local
background thread and runs signal tasks in eager mode, so the desktop app needs
no Redis or separate worker. The window remembers its size and position, uses
one instance only, and has a menu for the data folder, logs and zoom. Backend
logs go to the desktop logs folder. CI builds the same installer in the
`desktop` job and uploads it as the `aegis-desktop-windows` artifact.

Strategy code on the desktop runs in a child process of the bundled backend
exe (`LocalProcessSandboxRunner`). Each run gets a clean environment, a
temporary working folder, a 15 second timeout and an output size limit, so the
app needs no Docker or extra Python. This gives process isolation, not the full
kernel isolation of the Docker sandbox. To use an external sandbox runner
instead, set `SANDBOX_RUNNER_URL` (and its token) before you start the app.

The Help menu has **Check for Updates**, **Roll Back Update** and **Set Update
Feed URL...**. The default feed is
`https://api.github.com/repos/Mxdxrx1357/Aegis/releases/latest`. That repository
is private today, so the feed returns 404 and the app reports that no release
is published. Set the feed in **Set Update Feed URL...** (stored in
`update-settings.json` in the app data folder) or with `AEGIS_UPDATE_URL`; the
environment variable wins. The app accepts https feeds only. Plain http is
allowed only for localhost staging feeds. A feed must return `tag_name` (or
`version`) and `html_url` (or `url`).

The Help menu always shows the last update check time and result, including
failed silent checks at startup. When a newer release has an installer asset
with a published `digest: sha256:...` (GitHub releases do), **Update Available**
offers **Download and verify installer**. Aegis downloads the asset, checks its
SHA-256 checksum and opens it only when the checksum matches; a mismatch
removes the file and shows a warning. Releases without a checksum fall back to
opening the release page. **Roll Back Update** uses the same verified download
for the recorded previous version and needs a feed URL with a `/latest` path or
a `{version}` placeholder. Run the updater tests with `node --test
updater.test.js` in `desktop/`.

The desktop build uses the local Electron copy in
`desktop/node_modules/electron/dist`. If that folder is missing, download the
Electron binary before building.

## Configuration

All settings are read from environment variables. Defaults are safe for local
development only.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev-only insecure key | Django secret key. Set it in production. |
| `DJANGO_DEBUG` | `true` | Set to `false` in production. |
| `AEGIS_LOG_FORMAT` | `plain` | Log line format: `plain` or `json` (one JSON object per line with `timestamp`, `level`, `logger`, `message`, `request_id` and optional `exception`/`stack_info`). Unknown values fall back to `plain`. |
| `DJANGO_ALLOWED_HOSTS` | localhost, 127.0.0.1 | Comma-separated allowed hosts. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | frontend dev origins | Comma-separated trusted origins. |
| `DJANGO_SECURE_SSL` | `true` | HTTPS redirect when `DJANGO_DEBUG=false`. |
| `POSTGRES_DB` | unset (SQLite) | Enables PostgreSQL when set. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | `aegis` / `aegis` | Database credentials. |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `127.0.0.1` / `5432` | Database address. |
| `CELERY_BROKER_URL` | `redis://127.0.0.1:6379/0` | Celery broker. |
| `EVENTS_REDIS_URL` | `CELERY_BROKER_URL` | Redis pub/sub URL for event wakes. Set empty to keep notifications in one process. Published payloads carry a per-process origin so a process ignores its own echo and bumps a topic version once per change; a plain topic payload from an older process still wakes it. A Redis failure logs a warning and shows as degraded in the service health panel. |
| `AEGIS_SESSION_IDLE_TIMEOUT_MINUTES` | `30` | End an idle browser session after this many minutes. Set 0 to disable. |
| `AEGIS_SESSION_BIND_USER_AGENT` | `true` | End a session when the browser user-agent string changes. Set false to keep it. |
| `AEGIS_SESSION_BIND_IP` | `false` | End a session when the client IP address changes. Off by default because mobile networks change IP addresses. |
| `BINANCE_KLINE_STREAM_URL` | `wss://stream.binance.com:9443` | Binance websocket base URL. If Binance answers HTTP 451 from your region, use `wss://data-stream.binance.vision` for public market data. |
| `REALTIME_STREAM_REFRESH_SECONDS` | `60` | Seconds between stream subscription refreshes. |
| `REALTIME_STREAM_DISCOVERY_SECONDS` | `2` | Seconds between checks for active stream list changes. |
| `REALTIME_STREAM_RECONNECT_SECONDS` | `5` | Delay before reconnecting a failed stream. |
| `REALTIME_STREAM_HEARTBEAT_SECONDS` | `30` | How often the stream worker records its `realtime_stream` service heartbeat. |
| `FRONTEND_URL` | `http://127.0.0.1:3000` | Base URL used in password reset links. |
| `EMAIL_BACKEND` | console in debug, SMTP in production | Django email backend. |
| `EMAIL_HOST` / `EMAIL_PORT` | `localhost` / `587` | SMTP server. |
| `EMAIL_USE_TLS` | `true` | Use TLS for SMTP. |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | empty | SMTP credentials. |
| `DEFAULT_FROM_EMAIL` | `Aegis <noreply@aegis.local>` | Sender address of transactional emails. |
| `EMAIL_TIMEOUT` | `10` | SMTP connection timeout in seconds. |
| `EMAIL_OUTBOX_MAX_ATTEMPTS` | `5` | Attempts before a queued transaction email is marked failed. |
| `EMAIL_OUTBOX_RETRY_BASE_SECONDS` | `60` | First retry delay for queued email; later attempts double it. |
| `EMAIL_OUTBOX_RETRY_MAX_SECONDS` | `3600` | Maximum retry delay for queued email. |
| `DOCKER_GID` | `999` | Docker socket group id for the Compose runner service. |
| `SANDBOX_RUNNER_URL` | unset | Runner service URL. Compose sets `http://runner:8081`. |
| `SANDBOX_RUNNER_TOKEN` | empty | Shared bearer token for runner requests. Required by the runner service. |
| `SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE` | `2` | Sandbox runs per workspace at once. |
| `SANDBOX_SLOT_TTL_SECONDS` | `120` | Seconds before a sandbox slot expires. |
| `SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE` | `60` | Accepted runs per workspace per minute. |
| `SANDBOX_RUNNER_MAX_CONCURRENT_RUNS` | `8` | Runner-service sandbox containers across all workspaces. |
| `SANDBOX_RUNNER_TIMEOUT_SECONDS` | `30` | Worker HTTP timeout for one runner request. |
| `ALERT_WEBHOOK_TIMEOUT_SECONDS` | `5` | Outbound alert webhook timeout. |
| `ALERT_DELIVERY_MAX_ATTEMPTS` | `4` | Attempts before an alert delivery is marked failed. |
| `ALERT_RETRY_BASE_SECONDS` | `60` | First retry delay; later attempts double it. |
| `ALERT_RETRY_MAX_SECONDS` | `3600` | Maximum retry delay. |
| `PAPER_DATA_QUALITY_BLOCK_ENABLED` | `true` | Block paper fills when recent candle quality is bad. |
| `PAPER_QUALITY_RECENT_BARS` | `48` | Newest bars checked before a paper fill. |
| `PAPER_RUNNER_FAILURE_PAUSE_THRESHOLD` | `3` | Runner failures before a link auto-pauses. |
| `PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES` | `60` | Minutes before a link paused for repeated runner failures retries on its own. `0` keeps it paused until manual resume. |
| `MARKET_DATA_CRYPTO_PROVIDER` | `binance` | Registered provider used first by the crypto candle sync. |
| `MARKET_DATA_EQUITIES_PROVIDER` | `yahoo` | Registered provider used first by the equities candle sync. `stooq` remains registered as a failover. |
| `MARKET_DATA_FALLBACK_ENABLED` | `true` | Try the next capable registered provider (Kraken for crypto; Stooq for equities) when the primary fails or cannot serve a request. |
| `MARKET_DATA_REPAIR_ENABLED` | `true` | Repair gaps and bad candles on schedule. |
| `MARKET_DATA_CROSS_CHECK_ENABLED` | `true` | Compare Binance and Kraken closes on schedule. |
| `MARKET_DATA_CROSS_CHECK_TOLERANCE` | `0.02` | Relative close difference that opens a quality incident. |
| `MARKET_DATA_PROVIDER_CHECK_ENABLED` | `true` | Probe every registered provider every six hours and raise service health alerts on drift. |
| `KRAKEN_API_BASE_URL` | `https://api.kraken.com` | Kraken public API base URL. |
| `BINANCE_API_BASE_URL` | `https://api.binance.com` | Binance public REST host. If Binance answers HTTP 451 from your region, set `https://data-api.binance.vision` for public market data. |
| `SERVICE_HEARTBEAT_STALE_SECONDS` | `600` | Heartbeat age before a service is stale. |
| `SERVICE_QUEUE_BACKLOG_MINUTES` | `30` | Age before queue work counts as backlog. |
| `HOSTNAME_FOR_HEARTBEATS` | empty | Host label stored with service heartbeats and scheduled job runs. |
| `SCHEDULED_JOB_LEASE_SECONDS` | `300` | Lease lifetime for a running scheduled job; raise it for long-running tasks. |
| `SCHEDULED_JOB_MAX_ATTEMPTS` | `3` | Consecutive failures before a scheduled job is dead-lettered. |
| `SCHEDULED_JOB_RETRY_BASE_SECONDS` | `60` | First retry delay; doubles per attempt. |
| `SCHEDULED_JOB_RETRY_MAX_SECONDS` | `3600` | Cap for the scheduled job retry delay. |
| `PAPER_DRIFT_MAX_RETURN_GAP` | `0.10` | Return gap that records backtest drift. |
| `PAPER_DRIFT_MAX_DRAWDOWN_GAP` | `0.10` | Drawdown gap that records backtest drift. |
| `PAPER_DRIFT_MIN_TRADES` | `5` | Minimum paper trades before drift checks run. |
| `PAPER_DRIFT_AUTO_PAUSE_ENABLED` | `false` | Auto-pause links when drift is detected. |
| `REPORTING_MAX_ROWS` | `10000` | Maximum rows in one CSV report. |
| `BACKTEST_RUN_RETENTION_DAYS` | `0` | Days before unpinned terminal backtest runs are pruned. `0` keeps them forever; pinned runs are never pruned. |
| `EXPERIMENT_RETENTION_DAYS` | `0` | Days before research experiments are pruned. `0` keeps them forever. |
| `REQUIRE_EMAIL_VERIFICATION` | `false` | Require a verified email before login. |
| `EMAIL_VERIFICATION_TTL_HOURS` | `24` | Verification link lifetime in hours. |
| `TWO_FACTOR_ISSUER` | `Aegis` | Issuer name in the authenticator URI. |
| `TWO_FACTOR_CHALLENGE_TTL_SECONDS` | `300` | Lifetime of a 2FA login challenge. |
| `WORKSPACE_INVITATION_TTL_DAYS` | `7` | Lifetime of a workspace invitation link. |
| `AUTH_LOGIN_IP_RATE` | `10/min` | Login throttle per IP address. |
| `AUTH_LOGIN_EMAIL_RATE` | `5/min` | Login throttle per email address. |
| `AEGIS_API_URL` | `http://127.0.0.1:8000` | Backend address for the Next.js proxy. |
| `AEGIS_PORT` | `8000` | Localhost port for the desktop backend. Electron picks a free port. |
| `AEGIS_DB_PATH` | `backend/db.sqlite3` | SQLite database path. The desktop app sets this. |
| `AEGIS_FRONTEND_DIR` | unset | Exported frontend folder. The desktop app sets this. |
| `AEGIS_TEST_DOCKER` | unset | Set to `1` to run the opt-in Docker test. |
| `AEGIS_TEST_LIVE_PROVIDERS` | unset | Set to `1` (all) or a comma-separated provider list to run the opt-in live provider smoke test. |
| `AEGIS_TEST_LIVE_PROVIDER_TIMEOUT` | `10` | Per-request timeout in seconds for the live provider smoke test. |
| `AEGIS_ALLOW_LIVE_TRADING` | `false` | Set to `true` to allow live broker connections and orders. |
| `AEGIS_BROKER_ENCRYPTION_KEY` | Django secret key | Key for encrypting broker credentials at rest. Set it in production. |
| `AEGIS_BROKER_ENCRYPTION_KEYS` | unset | Comma-separated rotation keys. The first key encrypts new data; old keys decrypt old data until rotation. |
| `AEGIS_SECRET_ENCRYPTION_KEYS` | unset | Rotation keys for workspace secrets such as SSO client secrets. Falls back to broker keys or `DJANGO_SECRET_KEY`. |
| `AEGIS_API_TOKEN_EXPIRY_REMINDER_DAYS` | `7` | Days before expiry when owners get one reminder email. Set `0` to disable. |
| `AEGIS_BROKER_REQUIRE_LIVE_APPROVAL` | `true` | Live mode needs approval by a second workspace member. |
| `AEGIS_BROKER_ENFORCE_TRADING_HOURS` | `true` | Block orders when the instrument market session is closed. |
| `AEGIS_BROKER_HTTP_TIMEOUT_SECONDS` | `10` | Broker HTTP request timeout in seconds. |
| `AEGIS_CELERY_TASK_ALWAYS_EAGER` | `false` | Run Celery `.delay()` tasks inline. The desktop app sets this to `true`. |

Market data sync timeframes (`1h`, `1d`) and lookback (`2 days`) are in
`backend/config/settings.py`. See `.env.production.example` for the Compose
stack.

## Testing

Backend, from `backend/` with the virtualenv active:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Focused suites while working on paper trading or backtests:

```bash
python manage.py test tests.test_paper_risk_and_reliability tests.test_paper_strategy_links
python manage.py test tests.test_backtesting_api tests.test_backtesting_tasks
```

The platform acceptance suite drives the whole paper workflow on one clean
test database: adapter ingestion, two strategy links, risk blocks and
limits, fills, snapshots, monitoring, worker interruption, duplicate checks
and reconstruction from persistent records.

```bash
python manage.py test tests.test_platform_acceptance
```

The autonomous paper acceptance suite drives the same loop only through the
scheduled paper tasks and their job ledger while bars arrive, and checks the
read-only operations status after every stage: a healthy loop, a worker
dying mid-catch-up, a tampered account halted by reconciliation and resumed
after repair, stalled catch-up landing in link auto-pause, and the workspace
kill switch skipping the paused window.

```bash
python manage.py test tests.test_paper_autonomous_acceptance
```

The market-data adapter contract suite runs the same checks against every
shipped adapter (Binance, Kraken, Yahoo Finance, Stooq and the CSV reader)
with small in-memory payloads, so it never touches the network:

```bash
python manage.py test tests.test_market_data_adapter_contract
```

The provider registry suite covers capability matching, provider
registration, task-level provider selection and capability-driven failover
without network access:

```bash
python manage.py test tests.test_market_provider_registry
```

The provider drift check suite validates the contract rules, probe windows,
alert raising/resolution per workspace and Beat registration:

```bash
python manage.py test tests.test_provider_drift_check
```

The opt-in live provider smoke test calls the real public endpoints of every
registered provider through the adapter contract. It is skipped unless
`AEGIS_TEST_LIVE_PROVIDERS` is set (to `1` for all providers or a
comma-separated list such as `binance,kraken,yahoo`), needs outbound network
access and writes nothing to the database:

```bash
AEGIS_TEST_LIVE_PROVIDERS=1 python manage.py test tests.test_live_provider_smoke
```

On the development network Binance, Kraken and Yahoo Finance pass while Stooq
currently returns an HTML browser-verification page instead of CSV; the
adapter and the smoke test report that explicitly, and the default equities
provider is `yahoo` with Stooq as failover.

The pre-registration and batch-experiment suite covers planned-run pinning,
exact-match attachment, sweep and walk-forward batch fingerprints, summary
sync and batch verification:

```bash
python manage.py test tests.test_experiment_preregistration
```

The experiment export and retention suite covers run and batch bundles,
checksum tampering, CSV rendering, the download API and permissions, the
`export_experiment` command, default-off retention, protection of pinned runs
and the combined retention pass:

```bash
python manage.py test tests.test_experiment_export_retention
```

The verification history suite covers stored reports per call, actor and
system attribution, drift and missing-result flags, the history API and
permissions, the `last_verification` badge payload, batch reports and cascade
deletion:

```bash
python manage.py test tests.test_experiment_verification_history
```

The opt-in Docker test builds the image and runs one real backtest. It is
skipped unless `AEGIS_TEST_DOCKER=1` is set:

```bash
AEGIS_TEST_DOCKER=1 python manage.py test tests.test_sandbox_docker
```

The opt-in real-time test connects to the live Binance websocket, waits for
the next closed 1-minute candle and checks that it triggers a paper strategy
link and order. It is skipped unless `AEGIS_TEST_REALTIME=1` is set:

```bash
AEGIS_TEST_REALTIME=1 python manage.py test tests.test_realtime_integration
```

Frontend, from `frontend/`:

```bash
bun run typecheck
bun run build
```

Browser tests use Playwright with Chromium. They need a migrated and seeded
backend plus a running frontend. From the repository root:

```bash
cd backend
python manage.py migrate
python manage.py prepare_e2e
python manage.py runserver 127.0.0.1:8000

# In a second terminal:
cd frontend
bun install
bunx playwright install chromium
bun run dev

# In a third terminal:
cd frontend
bun run e2e
```

The tests cover signup, workspace and strategy creation, the paper page with
its kill switch, equity chart, order form, portfolio limits, link performance
and account pause, and viewing a completed backtest. They also cover
operations alert settings, test send, deliveries, runner health and market
data quality, account security and 2FA, service health, alert actions, API
tokens, scheduled reports, paper account controls, workspace member
invitations (invite, resend, revoke), signed-in password change, the
accept-invite page, and sweep, walk-forward and portfolio backtests. Set
`AEGIS_FAST_PASSWORD_HASHER=1` on the backend to
use the fast MD5 hasher for test accounts, set `CELERY_BROKER_URL=memory://` so
queued studies do not need Redis, and set `AUTH_LOGIN_IP_RATE=100/min` and
`AUTH_LOGIN_EMAIL_RATE=100/min` so repeated demo logins do not hit the login
rate limits. See ADR 0026, ADR 0038
and ADR 0039.

Focused tests for the newer features:

```bash
python manage.py test tests.test_realtime tests.test_operations_api tests.test_password_reset
python manage.py test tests.test_alert_delivery tests.test_link_performance
python manage.py test tests.test_sandbox_runner_service tests.test_portfolio_limits
python manage.py test tests.test_market_quality tests.test_paper_safety_pauses
python manage.py test tests.test_eleven_features
python manage.py test tests.test_live_trading_preflight
```

Live external provider checks contact the real Microsoft and Google OpenID
Connect discovery and JWKS endpoints, the real Binance public API, and the
real Alpaca and Binance authentication endpoints. The test never places an
order. Run it from `backend/`:

```bash
AEGIS_TEST_LIVE_PROVIDERS=1 python manage.py test tests.test_live_external_integrations
```

To verify real broker accounts, set any of these before the command:

- `AEGIS_TEST_ALPACA_API_KEY`, `AEGIS_TEST_ALPACA_API_SECRET`, optional
  `AEGIS_TEST_ALPACA_MODE` (default `paper`)
- `AEGIS_TEST_BINANCE_API_KEY`, `AEGIS_TEST_BINANCE_API_SECRET`
- `AEGIS_TEST_IBKR_BASE_URL`, `AEGIS_TEST_IBKR_ACCOUNT_ID`, optional
  `AEGIS_TEST_IBKR_TOKEN`
- `AEGIS_TEST_MT5_BASE_URL`, optional `AEGIS_TEST_MT5_TOKEN`

The scheduled **Production verification** workflow runs every day at 03:17 UTC
and on manual dispatch. It runs the live Binance stream test and starts the
production Compose stack to verify one worker-to-sandbox paper order through
`verify_compose_paper_link`. See
[documentation/deployment.md](documentation/deployment.md).

Check production settings before a deployment with:

```bash
python manage.py production_preflight
```

The command fails on unsafe settings such as `DJANGO_DEBUG=true`, the example
secret, SQLite, an in-memory broker, a console email backend or an HTTP
frontend URL. It also warns about localhost broker and mail settings and a
missing sandbox runner URL.

Run a read-only load smoke test against a seeded server with:

```bash
python scripts/load_smoke.py --base-url http://127.0.0.1:8000 \
  --requests 200 --concurrency 20
```

The script signs in once, sends read requests with a fixed session cookie and
prints p50, p95, maximum latency and requests per second. It exits with status
1 when a request fails. Use a test account and `AUTH_LOGIN_EMAIL_RATE` above
the default for repeated runs.

For a longer endurance run, use the soak script:

```bash
python scripts/soak.py --base-url http://127.0.0.1:8000 \
  --duration 900 --interval 5
```

It polls `/healthz/`, `/readyz/` and `/metrics/` without signing in, reports
failed checks and the drift of `aegis_process_resident_memory_bytes`,
`aegis_process_threads` and `aegis_process_cpu_seconds_total` between the first
and last sample, and exits with status 1 when checks fail or memory grows by
more than `--max-memory-growth-mb` (default 32) or threads grow by more than
`--max-thread-growth` (default 4). The process metrics describe the web
process that answers the scrape; watch Celery workers separately.

Tests never run strategy code on the host. They use `FakeStrategyRunner` and
saved Binance fixtures. Only the opt-in real-time test makes a network call.

GitHub Actions runs these checks on every push and pull request. The workflow
is in `.github/workflows/ci.yml`. It has five jobs:

- **Backend:** Django system check, missing migration check and the full test
  suite on SQLite with Python 3.12.
- **Backend on PostgreSQL 16:** the same migration check and test suite
  against a PostgreSQL service container.
- **Frontend:** `bun install --frozen-lockfile`, typecheck and production
  build.
- **Workflow lint:** `actionlint` over the workflow files.
- **Browser tests:** migrate and seed a SQLite database, start Django and
  Next.js, install Chromium and run Playwright.

The opt-in Docker test is skipped in CI. The scheduled Production
verification workflow runs the live Binance test and the production Compose
worker-to-sandbox check.

If a push shows no workflow run at all, the repository or account cannot
start Actions. Check GitHub **Settings → Billing and plans** (a payment
method or spending limit block stops every workflow, including scheduled
ones) and **Settings → Actions → General** for workflow permissions. After
billing or permissions are fixed, open **Actions → CI → Run workflow** for
`main` (or re-run the latest commit's run). The PostgreSQL job, the
`sdk.yml` regeneration of the TypeScript SDK and the production
verification workflow resume on their own once runs are allowed. Until then,
local runs on SQLite are the only executed proof and PostgreSQL behaviour
(including row locking and the desktop migration list) is unverified.

## API overview

Session-based REST endpoints under `/api/v1/`. Every endpoint except signup
and login requires an authenticated session. Workspace-scoped endpoints return
404 when the caller is not a member. Viewers can read only; owners, admins and
members can write. The only viewer POSTs are compute-only simulations, code
checks and the caller's own alert read markers, plus deleting a comment the
viewer wrote. `backend/tests/test_workspace_access_matrix.py` walks the URL
resolver and checks every workspace route and method against these rules.

Login is rate limited per IP and per email. Signup and password reset are
rate limited per IP. Candle reads are rate limited per user.

<details>
<summary><strong>Full endpoint list</strong></summary>

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/auth/signup/` | Create an account and start a session |
| POST | `/api/v1/auth/login/` | Start a session. Returns a 2FA challenge when 2FA is enabled |
| POST | `/api/v1/auth/logout/` | End the session |
| GET | `/api/v1/auth/me/` | Current user |
| POST | `/api/v1/auth/password/change/` | Change the signed-in user password (`current_password`, `new_password`) |
| POST | `/api/v1/auth/password-reset/` | Email a password reset link |
| POST | `/api/v1/auth/password-reset/confirm/` | Set a new password from a reset link |
| POST | `/api/v1/auth/verify-email/` | Verify an email address from the emailed token |
| POST | `/api/v1/auth/verify-email/resend/` | Send a new verification email |
| POST | `/api/v1/auth/2fa/login/` | Complete a 2FA login with a code or recovery code (`challenge`, `code`) |
| POST | `/api/v1/auth/2fa/setup/` | Start 2FA setup and return `secret` and `otpauth_uri` |
| POST | `/api/v1/auth/2fa/enable/` | Confirm a code and return recovery codes |
| POST | `/api/v1/auth/2fa/disable/` | Disable 2FA after checking `password` |
| GET | `/api/v1/workspaces/` | Workspaces of the current user |
| POST | `/api/v1/workspaces/` | Create a workspace (caller becomes owner) |
| GET | `/api/v1/workspaces/{workspace_id}/audit/` | Workspace audit events. Query: `action`, `limit` |
| GET | `/api/v1/workspaces/{workspace_id}/alerts/` | Workspace alerts. Query: `status` (`open`, `resolved`, `all`) |
| POST | `/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/resolve/` | Resolve one alert |
| POST | `/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/acknowledge/` | Acknowledge one alert and stop escalation |
| POST | `/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/snooze/` | Snooze one alert (`snoozed_until`) |
| POST | `/api/v1/workspaces/{workspace_id}/alerts/{alert_id}/assign/` | Assign an alert (`assigned_to`) or clear it |
| GET | `/api/v1/workspaces/{workspace_id}/system-health/` | Service heartbeats, scheduled job ledger and queue backlog health |
| POST | `/api/v1/workspaces/{workspace_id}/scheduled-jobs/{job_name}/acknowledge/` | Clear a dead-lettered scheduled job so it runs again (owner or admin) |
| GET | `/api/v1/workspaces/{workspace_id}/api-tokens/` | List workspace API tokens |
| POST | `/api/v1/workspaces/{workspace_id}/api-tokens/` | Create an API token with `read` and optional `write` scopes and expiry. The raw token shows once |
| PATCH | `/api/v1/workspaces/{workspace_id}/api-tokens/{token_id}/` | Set or clear the token expiry (`expires_at`) |
| POST | `/api/v1/workspaces/{workspace_id}/api-tokens/{token_id}/revoke/` | Revoke an API token |
| GET | `/api/v1/workspaces/{workspace_id}/members/` | List workspace members and roles |
| PATCH/DELETE | `/api/v1/workspaces/{workspace_id}/members/{membership_id}/` | Change a member role or remove a member (owner or admin) |
| GET/POST | `/api/v1/workspaces/{workspace_id}/invitations/` | List pending invitations or invite a member by email and role |
| DELETE | `/api/v1/workspaces/{workspace_id}/invitations/{invitation_id}/` | Revoke a pending invitation |
| GET | `/api/v1/workspaces/invitations/lookup/?token=...` | Public lookup of an invitation by token |
| POST | `/api/v1/workspaces/invitations/accept/` | Accept an invitation as the signed-in invited user |
| GET/PATCH | `/api/v1/workspaces/{workspace_id}/sso/` | Read or update single sign-on settings (provider, domain, client ID, Microsoft tenant, OIDC issuer, write-only client secret) |
| GET | `/api/v1/auth/sso/discover/` | Find workspace SSO providers by `email` or `domain` |
| POST | `/api/v1/auth/sso/microsoft/` | Sign in with a Microsoft ID token or authorization code |
| POST | `/api/v1/auth/sso/oidc/` | Sign in with a generic OpenID Connect ID token or authorization code |
| GET | `/api/v1/auth/sso/authorize/` | Build the provider authorization URL and signed state for redirect SSO |
| POST | `/api/v1/auth/sso/callback/` | Complete an authorization code SSO login |
| GET/POST | `/api/v1/workspaces/{workspace_id}/brokers/kill-switch/` | Read the workspace live kill switch or pause/resume it (`action`, optional `reason`). Pausing cancels all open broker orders |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/` | List broker connections |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/` | Add a simulated, Alpaca, Binance, Interactive Brokers or MT5 bridge connection |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/` | One broker connection (no credentials) |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/verify/` | Check the broker connection |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/disable/` | Disable a broker connection |
| PATCH | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/` | Update connection name or symbol map |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/account/` | Broker account snapshot and positions |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/stream/` | Server-sent events with live positions, account and orders |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/live-approval/{request,approve,reject}/` | Request, approve or reject live mode (two-person rule) |
| GET/POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/reconciliation/` | List or run reconciliation reports |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/incidents/` | List broker incidents |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/incidents/{incident_id}/{acknowledge,resolve}/` | Acknowledge or resolve an incident |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/` | List broker orders |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/` | Send a broker order. Optional `client_order_id` makes retries return the original order with `replayed: true` |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/{order_id}/cancel/` | Cancel an open broker order |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/orders/sync/` | Refresh open orders from the broker and store fills and cancels |
| GET | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/` | List automatic broker strategy links |
| POST | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/` | Link a strategy version to a broker account |
| PATCH | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/{link_id}/` | Pause, resume or change quantity of a broker strategy link |
| DELETE | `/api/v1/workspaces/{workspace_id}/brokers/{connection_id}/strategies/{link_id}/` | Remove a broker strategy link |
| GET | `/api/v1/workspaces/{workspace_id}/reports/` | List scheduled CSV reports |
| POST | `/api/v1/workspaces/{workspace_id}/reports/` | Create a daily or weekly CSV report |
| GET | `/api/v1/workspaces/{workspace_id}/reports/{report_id}/` | One scheduled report |
| PATCH | `/api/v1/workspaces/{workspace_id}/reports/{report_id}/` | Change a scheduled report |
| DELETE | `/api/v1/workspaces/{workspace_id}/reports/{report_id}/` | Delete a scheduled report |
| POST | `/api/v1/workspaces/{workspace_id}/reports/{report_id}/run/` | Send a scheduled report now |
| GET | `/api/v1/workspaces/{workspace_id}/reports/export/{section}/` | Export CSV: `performance`, `trades` or `alerts` |
| GET | `/api/v1/workspaces/{workspace_id}/notifications/` | Read alert delivery settings |
| PATCH | `/api/v1/workspaces/{workspace_id}/notifications/` | Set channels, quiet hours, severity routing, escalation minutes and webhook format |
| GET | `/api/v1/workspaces/{workspace_id}/notifications/deliveries/` | Alert delivery view. Query: `status` (`attention`, `all`, delivery statuses) |
| POST | `/api/v1/workspaces/{workspace_id}/notifications/test/` | Send a test alert through enabled channels |
| GET | `/api/v1/instruments/` | List instruments. Filters: `market`, `exchange`, `search` |
| GET | `/api/v1/instruments/quality/` | Quality status per market and instrument |
| GET | `/api/v1/instruments/quality/incidents/` | Market quality incidents. Query: `status` (`open`, `muted`, `resolved`, `all`) |
| POST | `/api/v1/instruments/quality/incidents/{incident_id}/resolve/` | Close a quality incident with an optional note |
| POST | `/api/v1/instruments/quality/incidents/{incident_id}/mute/` | Mute a quality incident (`minutes`, 1 to 10080) |
| GET | `/api/v1/instruments/{id}/` | One instrument |
| GET | `/api/v1/instruments/{id}/candles/` | Candles. Query: `timeframe` (required), `start`, `end`, `limit` |
| GET | `/api/v1/instruments/{id}/corporate-actions/` | Corporate actions for one instrument |
| GET | `/api/v1/instruments/{id}/quality/` | Candle quality summary. Query: `timeframe` (required) |
| GET | `/api/v1/workspaces/{workspace_id}/runner-health/` | Sandbox runner mode, reachability, quotas and recent runs |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/` | List strategies |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/` | Create a strategy |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/` | One strategy |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/` | List versions, newest first |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/` | Add an immutable version |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/` | One version |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/run/` | Run a version in the sandbox |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/` | List backtest runs |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/` | Queue a backtest and return a pending run. Identical completed runs return `cached: true` |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/sweeps/` | List parameter sweep and walk-forward batches |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/sweeps/` | Queue a parameter sweep (`parameter_grid`) or walk-forward (`kind`, `train_bars`, `test_bars`) |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/sweeps/{batch_id}/` | One batch with runs and ranking |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/portfolio/` | List portfolio backtests |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/portfolio/` | Queue a multi-leg portfolio backtest |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/portfolio/{portfolio_id}/` | One portfolio backtest with legs and combined equity |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/{run_id}/` | One run with metrics, equity curve and trades |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/{run_id}/trades.csv/` | Download trades as CSV |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/experiments/` | List registered research experiments |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/experiments/` | Register a completed run (`run_id`) or a sweep/walk-forward batch (`batch_id`) with optional `name`, `hypothesis`. Exactly one target is required; an existing fingerprint returns the experiment with `created: false` (`200`) instead of a duplicate |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/experiments/pre-register/` | Pin a planned single backtest before any run exists (same fields as backtest submission plus optional `name`, `hypothesis`); returns the pre-registered experiment |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/attach/` | Attach a completed run (`run_id`) to a pre-registered experiment; rejected with `400` unless the run's fingerprint matches |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/` | One experiment with its kind, state, definition, hashes, metrics snapshot and `last_verification` |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/verifications/` | Stored verification history for the experiment, newest first |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/export/` | Download an archival bundle (`format=json`, default) or runs CSV (`format=csv`) as an attachment with an `X-Aegis-Bundle-Checksum` header; audited as `experiment.exported` |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/experiments/{experiment_id}/verify/` | Rerun the pinned backtest or every completed run in a pinned batch and report whether the experiment reproduces |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/` | List paper accounts |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/` | Create a paper account. Optional `slippage_bps`, `spread_bps`, `fill_delay_seconds`, `volume_limit_pct` |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/` | One account with positions |
| PATCH | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/` | Set or clear risk limits |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/control/` | Read account pause state |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/control/` | Set the account kill switch or clear a safety pause |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/reset/` | Clear trades and restore starting cash |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/clone/` | Clone account settings into a new empty account |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/archive/` | Archive or restore an account (`archived`) |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/cash-adjustment/` | Add or remove cash (`amount`, `reason`) |
| POST | `/api/v1/workspaces/{workspace_id}/paper/bulk-control/` | Pause or resume many accounts or links (`action`, `scope`) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/operations/status/` | Read-only autonomous paper-operation status: `ok`/`degraded`/`halted`, coded issues, accounts and pause reasons, links, open orders, open alerts, paper job liveness and reconciliation state |
| GET | `/api/v1/workspaces/{workspace_id}/paper/incidents/` | Paper incident timeline (safety, data, link, drift, risk-limit and execution-anomaly alerts plus audits). Query: `account_id`, `link_id`, `limit` |
| GET | `/api/v1/workspaces/{workspace_id}/paper/risk-decisions/` | Recorded paper risk-limit decisions, newest first. Query: `account_id`, `link_id`, `outcome`, `stage`, `limit` |
| GET | `/api/v1/workspaces/{workspace_id}/paper/execution-anomalies/` | Recorded paper execution anomalies, newest first. Query: `account_id`, `link_id`, `code`, `limit` |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/equity-history/` | Daily equity snapshots, oldest first |
| GET | `/api/v1/workspaces/{workspace_id}/paper/control/` | Read the kill switch |
| POST | `/api/v1/workspaces/{workspace_id}/paper/control/` | Pause or resume all automatic links |
| GET | `/api/v1/workspaces/{workspace_id}/paper/portfolio/` | Read workspace portfolio limits and exposures |
| PATCH | `/api/v1/workspaces/{workspace_id}/paper/portfolio/` | Set workspace portfolio limits |
| POST | `/api/v1/workspaces/{workspace_id}/paper/portfolio/simulate/` | Simulate target weights and report limit breaches without placing orders |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/ledger/` | List append-only cash ledger entries in sequence order |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/reconciliation/` | Compare stored cash, ledger, orders, fills and lifecycle events |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/` | List orders with fills and lifecycle events |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/` | Place a paper order. Optional `client_order_id` and `expires_at` |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/{order_id}/` | One order with fills and lifecycle events |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/{order_id}/cancel/` | Cancel a pending order or a partially filled order's remainder |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/` | List strategy links |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/` | Link a strategy version |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | One strategy link |
| PATCH | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | Change active flag, quantity or parameters |
| DELETE | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | Delete a strategy link |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/performance/` | Per-link paper performance and matching backtest comparison |

</details>

### Strategy contract

A strategy version defines:

```python
def generate_signals(prices, parameters):
    """prices: list of positive prices. parameters: JSON object.

    Return one signal per price: -1 short, 0 flat, 1 long.
    """
    return [0] * len(prices)
```

Strategy versions have no update or delete endpoints. A run takes
`{"prices": [...]}` and optional `parameters`, returns `{"signals": [...]}`,
maps input errors to 400 and sandbox errors to 502.

### Market data ingestion

`apps.markets.adapters.BinanceSpotAdapter` reads public klines from the
Binance Spot API. `apps.markets.ingestion.ingest_from_adapter` stores candles
with an idempotent upsert:

```python
from apps.markets.adapters import BinanceSpotAdapter
from apps.markets.ingestion import ingest_from_adapter

result = ingest_from_adapter(
    adapter=BinanceSpotAdapter(),
    instrument=instrument,
    timeframe="1h",
    start=start,
    end=end,
)
```

Ingestion is a service call, not an HTTP endpoint. Load initial history for a
new instrument with the management command, which works through the provider
registry and fails at the end if any series could not be fetched:

```bash
python manage.py sync_candles --instrument BINANCE:BTCUSDT --timeframe 1h
python manage.py sync_candles --replace   # every active instrument, 5m/15m/1h/4h/1d
```

`sync_candles` keeps 500 closed bars per series by default (`--bars`), reports
inserted and updated rows per series, and `--replace` removes stored rows
outside the fetched history. After that the paper chart keeps the newest bars
fresh on its own: `GET .../candles/?refresh=true` re-reads at most the last few
closed bars, at most once every 10 seconds per instrument and timeframe, and
never fails the read when the provider is down.

Each stored candle carries the `source` that wrote it (`binance`, `kraken`,
`yahoo`, `stooq`, `csv`, `binance:stream`, or an explicit `source=...`
argument) and a
`revision` number. When a later delivery changes OHLCV values, the previous
values are copied to `CandleRevision` before the row is updated, so a fallback
provider or a corrected bar can be audited without losing the original data.
`ingest_candles` accepts `source=`; `ingest_from_adapter` uses the adapter's
`provider_name` unless a source is passed. `GET .../candles/` includes
`source` and `revision` on each bar.

Candles stored before provenance existed have a blank source. Migration
`markets.0006` backfills them where the instrument exchange maps to one known
writer (`BINANCE` to `binance`, `KRAKEN` to `kraken`, `STOOQ` to `stooq`, and
the synthetic `AEGIS` exchange to `aegis`); rows on other exchanges stay blank
because the writer cannot be inferred. Revision numbers are not changed.
`python manage.py backfill_candle_sources` runs the same backfill again (for
example after restoring an old backup), with `--dry-run` and `--exchange`.
`seed_demo` downloads real provider history for its demo instruments first and
only falls back to generated bars (labelled `seed`) when no provider answers;
`seed_demo --synthetic` forces generated bars. Generated bars are never mixed
with provider bars: a generated series is kept as one clean window and is
replaced by provider history when `seed_demo` runs again with a provider
reachable or when the chart refreshes that series.

### Deterministic market-data replay

`apps.markets.replay.replay_candles` turns stored candles for one instrument
and timeframe into a canonical, read-only stream. Bars are ordered by
timestamp, timestamps are UTC with a `Z` suffix, and prices/volume are plain
decimals without exponents or trailing zeros. Each bar includes its current
`source` and `revision`. The SHA-256 digest covers the canonical JSON lines
joined by newlines with no trailing newline, so it matches the `jsonl` output
byte for byte. The summary counts missing bars between the first and last
replayed bar for fixed timeframes, `1w` and `1mo` (leading and trailing
range edges are not treated as gaps).

```powershell
python manage.py replay_market_data --instrument BINANCE:BTCUSDT --timeframe 1h --format summary
python manage.py replay_market_data --instrument BINANCE:BTCUSDT --timeframe 1h --start 2025-01-01T00:00:00Z --end 2025-01-31T23:59:59Z --source binance --format jsonl
```

`--instrument` accepts an instrument UUID or `EXCHANGE:SYMBOL`. `--start` and
`--end` are inclusive; naive timestamps are treated as UTC. `--fail-on-gaps`
prints the output and then exits with an error when missing bars are found.

## Project structure

```
.
├── backend/
│   ├── config/              Django settings and root URLs
│   ├── apps/
│   │   ├── accounts/        Users, auth and sessions
│   │   ├── workspaces/      Tenancy, roles and audit log
│   │   ├── markets/         Instruments, candles, adapters and tasks
│   │   ├── analytics/       Pure quantitative research library
│   │   ├── strategies/      Versions, runner and Docker sandbox
│   │   ├── backtesting/     Engine, metrics, API and Celery tasks
│   │   ├── paper_trading/   Accounts, orders, risk limits, links, stream and tasks
│   │   ├── brokers/         Broker connections, adapters, orders, strategy links and account snapshots
│   │   └── mailer/          Transactional email outbox and retry worker
│   ├── tests/               Backend test suite and fixtures
│   └── manage.py
├── frontend/
│   ├── app/                 Routes: /, /backtests, /paper, /brokers, /operations, /reset-password
│   ├── components/          Shared UI
│   ├── features/            Feature modules and API clients
│   ├── hooks/               Shared React hooks
│   └── lib/                 Utilities
├── desktop/                 Electron shell and Windows packaging
├── infrastructure/docker/   Sandbox, backend, worker and frontend images
├── documentation/           Architecture, database, conventions, deployment and ADRs
├── scripts/                 Verification scripts
├── docker-compose.yml       Local PostgreSQL and Redis
└── docker-compose.prod.yml  Full production-style Compose stack
```

## Documentation

- [Architecture](documentation/architecture.md)
- [Threat model](documentation/threat-model.md)
- [Database design](documentation/database.md)
- [Development conventions](documentation/conventions.md)
- [Deployment guide](documentation/deployment.md)
- [Architecture decision records](documentation/decisions/README.md) — index
  of all 91 ADRs, from tenancy and sandbox isolation to the live-trading
  readiness preflight
- [Compliance review](documentation/compliance/broker-trading-review.md)
- [Follow-up roadmap](documentation/roadmap-followups.md)
- [Frontend guide](frontend/README.md)
- [Docker assets](infrastructure/docker/README.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [License (MIT)](LICENSE)

Key decisions to read first:

| ADR | Topic |
| --- | --- |
| [0007](documentation/decisions/0007-strategy-execution-isolation.md) | Strategy execution isolation |
| [0017](documentation/decisions/0017-sandbox-hardening.md) | Sandbox hardening |
| [0018](documentation/decisions/0018-background-backtests.md) | Background backtests |
| [0019](documentation/decisions/0019-paper-risk-limits-and-kill-switch.md) | Paper risk limits and kill switch |
| [0020](documentation/decisions/0020-reliable-automatic-paper-trading.md) | Reliable automatic paper trading |
| [0025](documentation/decisions/0025-paper-short-positions.md) | Short positions in paper trading |
| [0026](documentation/decisions/0026-browser-tests-and-paper-ui.md) | Browser tests and paper UI updates |
| [0027](documentation/decisions/0027-real-time-paper-stream.md) | Real-time Binance stream for automatic paper trading |
| [0028](documentation/decisions/0028-operations-alerts-and-audit-api.md) | Operations alerts and audit log API |
| [0029](documentation/decisions/0029-production-stack-and-password-reset.md) | Production Compose stack and password reset |
| [0030](documentation/decisions/0030-scheduled-production-verification.md) | Scheduled live Binance and Compose verification |
| [0031](documentation/decisions/0031-link-performance-and-backtest-comparison.md) | Per-link performance and backtest comparison |
| [0032](documentation/decisions/0032-dedicated-sandbox-runner-service.md) | Dedicated sandbox runner service |
| [0033](documentation/decisions/0033-alert-email-and-webhook-delivery.md) | Alert email and webhook delivery |
| [0034](documentation/decisions/0034-workspace-portfolio-limits.md) | Workspace portfolio limits |
| [0035](documentation/decisions/0035-alert-delivery-retries-quiet-hours-and-routing.md) | Alert retries, quiet hours and severity routing |
| [0036](documentation/decisions/0036-market-data-quality-monitor-and-fill-gate.md) | Market data quality monitor and fill gate |
| [0037](documentation/decisions/0037-paper-safety-pauses-and-kill-switches.md) | Paper safety pauses and kill switches |
| [0038](documentation/decisions/0038-operations-and-paper-dashboard-controls.md) | Operations and paper dashboard controls |
| [0048](documentation/decisions/0048-market-data-provenance-and-revisions.md) | Market-data provenance and revision history |
| [0049](documentation/decisions/0049-deterministic-market-data-replay.md) | Deterministic market-data replay |
| [0082](documentation/decisions/0082-autonomous-paper-acceptance.md) | Autonomous paper acceptance suite |
| [0091](documentation/decisions/0091-yahoo-finance-equities-provider.md) | Yahoo Finance equities provider as the default feed |
| [0092](documentation/decisions/0092-live-trading-readiness-preflight.md) | Live-trading readiness preflight |

## Roadmap

| # | Milestone | Status |
| - | --------- | ------ |
| 1 | Architecture and technical specification | Done |
| 2 | Repository and Django initialization | Done |
| 3 | Workspace and authentication system | Done |
| 4 | Market instruments and data ingestion | Done |
| 5 | Strategy engine, API, runner and sandbox | Done |
| 6 | Backtesting framework and dashboard page | Done |
| 7 | Paper trading engine, risk limits and dashboard page | Done |
| 8 | Frontend dashboard and analytics | Done |
| 9 | Broker connections, encrypted credentials, live order ticket, streaming, routing and order checks | Done |
| 10 | Analytics and observability | Done |
| 11 | Reliability, security and disaster recovery | Done |
| 12 | Production hardening, autonomous paper operation and research reproducibility | Done |

Remaining work is operational rather than code: enable the GitHub-hosted CI
workflows on the repository, finish the legal and compliance review, and turn
on live trading only after `live_trading_preflight --strict` passes.

## Safety and limitations

- **Live trading is opt-in.** Paper trading is the default. Broker
  connections work in simulated or paper mode first. Live mode needs
  `AEGIS_ALLOW_LIVE_TRADING=true`, and the server checks it again on every
  live order. Broker credentials are encrypted at rest and never returned by
  the API. Automatic broker strategy links run strategy code only in the
  sandbox and send target-position changes as market orders. New links start
  from the latest stored candle. Live connections also need approval by a
  second workspace owner or admin. Use paper mode until you verify the full
  flow. Read
  `documentation/compliance/broker-trading-review.md` before you enable live
  trading.
- **Strategy code is isolated.** Untrusted Python runs only in the Docker
  sandbox. In Compose, only the dedicated runner service mounts the Docker
  socket. Without Docker or a configured runner service, run and backtest
  requests fail with a clear error.
- **Paper trading is simulated only.** Market orders fill at the latest
  stored close adjusted for account slippage; limit orders fill at their limit
  price through a per-minute task. Long and short positions are supported
  without margin or borrow fees. Automatic links follow 1 (long), 0 (flat)
  and -1 (short) targets. Real-time automatic trading means paper orders on
  closed Binance candles, not orders on a real exchange.
- **Market data needs seeding.** New instruments need initial history from
  `ingest_from_adapter`. The scheduled sync keeps recent candles fresh and
  heals gaps within the lookback window.
- **Local defaults are not production settings.** Set `DJANGO_SECRET_KEY`,
  `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS` and database credentials before
  any shared deployment.
## License

Project Aegis is released under the [MIT License](LICENSE).
