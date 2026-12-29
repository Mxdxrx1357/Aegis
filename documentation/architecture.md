# Project Aegis — Architecture

## 1. Mission

Aegis lets users develop, evaluate, simulate and monitor algorithmic trading
strategies across several financial markets. It is infrastructure for many
independent algorithms, not one algorithm.

## 2. Requirements summary

### Markets

| Market | Asset classes | Initial support |
| --- | --- | --- |
| Cryptocurrency | BTC, ETH, etc. | Yes |
| Equities | Listed company shares | Yes |
| Forex | Currency pairs | Yes |
| ETFs | Exchange-traded funds | Yes |
| Indices | Market indices | Data and analysis |

Markets do not behave the same way. Crypto trades around the clock. Equities
and forex have sessions and holidays. Instruments differ in tick size,
contract size and currency. The model keeps these conventions explicit on the
`Instrument` instead of pretending every market is equal.

### Functional scope for v0.1

1. User authentication and workspace tenancy.
2. A provider-independent instrument registry.
3. Historical OHLCV storage.
4. A quantitative research library (descriptive statistics, indicators, risk
   metrics and later more advanced methods).
5. A backtesting engine that models costs, fills, sessions, missing data and
   corporate actions.
6. A paper trading engine with virtual accounts, orders and fills.
7. Read-only dashboards fed by REST and WebSockets.

### Explicit non-goals for v0.1

- Live trading and brokerage credentials.
- Kubernetes, Kafka and microservices.
- Strategies that run inside the Django process.

## 3. System shape

A modular monolith with independently scalable workers.

```
Next.js SPA  ──HTTP/WebSocket──►  Django + DRF  ──►  PostgreSQL
                                     │
                                     ├──►  Redis (cache, broker, channels)
                                     │
                                     └──►  Celery workers
                                             ├── data ingestion tasks
                                             ├── simulation sandbox (untrusted strategies)
                                             └── paper trading scheduler
```

### Modules (Django apps)

| App | Responsibility | Depends on |
| --- | --- | --- |
| `accounts` | Custom user, authentication, sessions and API tokens | — |
| `workspaces` | Tenant, membership, roles, invitations, audit log, alerts, quotas, billing and SSO settings | accounts |
| `markets` | Instruments, candles, exchange adapters, data quality repair and real-time ingestion | — (shared data) |
| `analytics` | Quantitative research engine. No trading logic. | numpy/pandas/scipy only |
| `strategies` | Strategy metadata, immutable versions and sandboxed runner execution | workspaces |
| `backtesting` | Backtest runs, fills, metrics and reports | markets, strategies |
| `paper_trading` | Virtual accounts with an append-only cash ledger, simulated OMS (orders with an explicit lifecycle event log, fills, cancellations, rejections and expiry), positions and valuation, reconciliation with a scheduled auto-halt/resume guard, risk limits evaluated by an independent risk-engine module (ADR 0079) with an append-only risk-decision log, drawdown monitoring, execution anomaly detection, safety pauses, automatic links and the real-time stream | markets, strategies, workspaces, journal |
| `journal` | Append-only unified event journal with stable event ids and correlation ids, deterministic replay and database comparison | — (replay reads `paper_trading` tables) |
| `brokers` | Encrypted broker connections, broker strategy links, order checks, reconciliation and live-trading gates | markets, strategies, workspaces |
| `reporting` | Scheduled reports and exports | paper_trading, workspaces |
| `mailer` | Transactional email outbox with retries | — |
| `observability` | Request IDs, metrics, tracing and error reporting | — |

Rules for dependencies:

- Lower-level apps never import higher-level apps.
- `analytics` must not import `strategies`, `backtesting`, `paper_trading`,
  `brokers` or `reporting`. Research must work without generating or executing
  orders.
- Apps talk through service functions, not by reaching into each other's
  models for writes.

### Quantitative engine

The mathematical engine is a pure Python package inside `apps/analytics`. It
takes arrays/Series and returns numbers. It has no Django models and no
database access, so it can be tested in isolation and reused by backtests,
paper trading and research notebooks.

Both simulation models share `apps.analytics.execution` (execution
assumptions and timeframe calendars). The vectorized research engine
(`apps.analytics.vectorized`) evaluates target-position signals over
open/close arrays in float64 and explores parameter grids in one pass; it
mirrors the bar engine's rules for fees and slippage. The event-driven
simulation engine (`apps.backtesting.event_engine`) processes bars
chronologically and turns signals into orders with an explicit lifecycle
(partial fills, rejections, cancellations, expiry), portfolio snapshots and
a deterministic event log that can be replayed. Stored backtest runs choose
`engine` = `bar` (default) or `event`; the engine version, fills, order
log and portfolio snapshots are persisted so verification replays the same
model.

### Strategy execution isolation

User-submitted Python never runs in the Django process. Strategy code runs in
a separate sandboxed worker with:

- a dedicated process (later: container) per run,
- CPU time, wall time and memory limits,
- no network access,
- a read-only virtual filesystem,
- market data passed in as arrays, not database connections,
- results returned as structured JSON.

The exact sandbox mechanism is recorded in ADR 0007 before the strategy engine
is built.

## 4. Technology decisions

| Technology | Purpose |
| --- | --- |
| Python 3.12+ | Main language |
| Django | Backend framework |
| Django REST Framework | REST APIs |
| Next.js + React + TypeScript | Frontend |
| PostgreSQL | Persistent database |
| Redis | Cache and message broker |
| Celery | Asynchronous workloads |
| NumPy / Pandas / SciPy | Numerical analysis |
| pytest | Automated tests |
| Docker | Local services and deployment |
| WebSockets | Live dashboard updates |

## 5. Security requirements

Non-negotiable:

- Password hashing through Django's default PBKDF2 hasher, secure session
  cookies, CSRF protection.
- Workspace-level authorization on every user-owned resource.
- Rate limiting on authentication and API endpoints.
- Secrets from environment variables, never from source control.
- Audit trail for important user and system events.
- Database backups.
- Resource limits and isolation for strategy execution.

The assets, actors, trust boundaries and the current mitigations and residual
risks for each threat are tracked in
[the threat model](threat-model.md).

## 6. Roadmap

| # | Milestone | State |
| --- | --- | --- |
| 1 | Architecture and technical specification | Done |
| 2 | Repository and Django initialization | Done |
| 3 | Workspace and authentication system | Done |
| 4 | Market instruments and data ingestion | Done |
| 5 | Mathematical strategy engine | Done (analytics library, strategy models, API, runner, run endpoint and sandbox image/harness) |
| 6 | Backtesting framework | Done (simulation engine, costs, metrics, API and dashboard page) |
| 7 | Paper trading engine | Done (accounts, orders, fills, positions, risk limits, automatic links and real-time stream) |
| 8 | Frontend dashboard and analytics | Done (strategies, backtests, paper trading and operations pages) |
| 9 | Production stack and operations | Done (production Compose, alerts, audit API and password reset) |
