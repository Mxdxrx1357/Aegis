# Project Aegis

Algorithmic trading and market intelligence platform.

Aegis is infrastructure for many independent trading strategies. It supports
multi-market data, backtesting and paper trading. It is not a single trading
algorithm.

## Repository layout

```
aegis/
├── backend/                 Django + DRF application
│   ├── config/              Project settings and URLs
│   ├── apps/
│   │   ├── accounts/        Authentication and sessions
│   │   ├── workspaces/      Tenancy, permissions and audit log
│   │   ├── markets/         Instruments and historical candles (milestone 4)
│   │   ├── strategies/      Strategy metadata, immutable versions and sandbox runner (milestone 5)
│   │   ├── backtesting/     Historical simulation and performance metrics (milestone 6)
│   │   ├── paper_trading/   Virtual accounts, orders and fills (milestone 7)
│   │   ├── portfolios/      Portfolio composition (planned)
│   │   └── analytics/       Quantitative research engine
│   ├── tests/
│   ├── manage.py
│   └── pytest.ini
├── frontend/                Next.js + TypeScript dashboard (milestone 8)
├── infrastructure/docker/   Docker assets including the strategy sandbox image
├── documentation/           Architecture, database design, conventions, ADRs
├── docker-compose.yml       PostgreSQL and Redis for local development
└── README.md
```

## Quick start (Windows PowerShell)

```powershell
cd aegis

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

cd backend
python manage.py migrate
python manage.py check
python manage.py test
```

By default the backend uses SQLite (`backend/db.sqlite3`) so the schema can be
tested without any services. To use PostgreSQL, start the stack and set the
database environment variables:

```powershell
docker compose up -d postgres redis

$env:POSTGRES_DB = "aegis"
$env:POSTGRES_USER = "aegis"
$env:POSTGRES_PASSWORD = "aegis"
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "5432"

python manage.py migrate
```

## API (v1)

Session-based REST endpoints under `/api/v1/`. All endpoints except signup and
login require an authenticated session.

| Method | Path | Purpose |
| ------ | ---- | ------- |
| POST | `/api/v1/auth/signup/` | Create an account and start a session |
| POST | `/api/v1/auth/login/` | Start a session with email and password |
| POST | `/api/v1/auth/logout/` | End the session |
| GET | `/api/v1/auth/me/` | Current user |
| GET | `/api/v1/workspaces/` | Workspaces of the current user |
| POST | `/api/v1/workspaces/` | Create a workspace (caller becomes owner) |
| GET | `/api/v1/instruments/` | List instruments. Filters: `market`, `exchange`, `search` |
| GET | `/api/v1/instruments/{id}/` | One instrument |
| GET | `/api/v1/instruments/{id}/candles/` | Historical candles. Query: `timeframe` (required), `start`, `end`, `limit` |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/` | List strategies in a workspace |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/` | Create a strategy (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/` | One strategy |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/` | List versions, newest first |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/` | Add an immutable version (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/` | One strategy version |
| POST | `/api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/run/` | Run a version through the sandbox runner (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/` | List backtest runs |
| POST | `/api/v1/workspaces/{workspace_id}/backtests/` | Queue a backtest and return a pending run (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/backtests/{run_id}/` | One backtest run with metrics, equity curve and trades |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/` | List paper accounts with cash and equity |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/` | Create a paper account (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/` | One paper account with positions |
| PATCH | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/` | Set or clear paper account risk limits (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/control/` | Read the workspace automatic trading kill switch |
| POST | `/api/v1/workspaces/{workspace_id}/paper/control/` | Pause or resume all automatic links (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/` | List paper orders with fills |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/` | Place a paper order (owner, admin, member) |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/{order_id}/cancel/` | Cancel a pending order (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/` | List strategy links for the account |
| POST | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/` | Link a strategy version for automatic trading (owner, admin, member) |
| GET | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | One strategy link |
| PATCH | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | Change active flag, quantity or parameters (owner, admin, member) |
| DELETE | `/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/` | Delete a strategy link (owner, admin, member) |

Login is rate limited per IP address and per email address. Signup is rate
limited per IP address. Candle reads are rate limited per user. Rates are in
`REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`.

Market data is shared: any signed-in user can read instruments and candles.
Ingestion is a service call (`apps.markets.ingestion.ingest_candles` or
`ingest_from_adapter`).

Workspace-scoped endpoints return 404 when the caller is not a member of the
workspace. Viewers can read only. Services write an append-only `AuditLog`
entry for important workspace events, for example `workspace.created`,
`strategy.version_added`, `backtest.completed` and `paper_order.filled`. Owners, admins and members can create
strategies and versions and run them. Strategy versions have no update or
delete endpoints. A run takes `{"prices": [...]}` and optional `parameters`,
returns `{"signals": [...]}`, maps input errors to 400 and sandbox errors to
502 (see ADR 0011).

`apps.strategies.runner` defines the `StrategyRunner` interface and
`run_strategy_version`. Inputs (code, positive prices, JSON parameters) and
outputs (`{"signals": [-1, 0, 1, ...]}` with one entry per price) are checked
before and after a run. `DockerSandboxRunner` in `apps.strategies.sandbox`
runs the version in a Docker container with no network. Tests use
`FakeStrategyRunner` and never run strategy code. See ADR 0007 and ADR 0010.

The sandbox image lives in `infrastructure/docker/sandbox/`. Build it from the
repository root before using the run endpoint or the backtest worker:

```powershell
docker build -t aegis-strategy-sandbox:latest infrastructure/docker/sandbox
```

The image runs `harness.py` as user `65534:65534`. It reads one JSON request
on stdin and writes `{"signals": [...]}` on stdout. Docker is required for
real strategy runs; the backend never runs strategy code on the host. The
runner adds `--network none`, a read-only root, a small `/tmp` tmpfs,
`--cap-drop ALL`, `--security-opt no-new-privileges` and a seccomp profile
from `infrastructure/docker/sandbox/seccomp.json`. The image base is pinned by
digest. Each workspace can have at most
`SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE` (default 2) sandbox runs at once.
Over the limit, the strategy run endpoint returns 429. A queued backtest run
is stored as failed, and a paper strategy link stores the error. See ADR 0017.

To build the image and run one real backtest end to end with one command, run
from the repository root with the backend virtualenv active:

```powershell
python scripts/verify_sandbox_backtest.py
```

The script builds the image, creates a small "Sandbox verification" workspace
with hourly candles and a simple strategy, submits one backtest through the
Docker sandbox and prints the result. It exits with code 1 on any failure.

An opt-in test does the same inside the test suite. It is skipped unless
`AEGIS_TEST_DOCKER=1` is set:

```powershell
$env:AEGIS_TEST_DOCKER="1"; python manage.py test tests.test_sandbox_docker
```

`apps.backtesting` runs a strategy version over stored candles with a selected
timeframe and date range, then simulates fills with fees and slippage. Signals
are target positions (-1 short, 0 flat, 1 long); the signal from one bar
executes at the next bar's open. The stored run holds metrics (total and
annualised return, volatility, max drawdown, Sharpe, Sortino, Calmar), the
curve and trades. Money stays `Decimal`; metrics use `float64`. A run needs 2
to 5000 candles. See ADR 0013.

The backtest API checks the request and stores a `pending` run. It sends the
run id to the Celery task `apps.backtesting.tasks.run_backtest_task` and
returns 202. A worker then runs the strategy in the Docker sandbox and stores
the completed or failed result. Poll `GET .../backtests/{run_id}/` until the
status is `completed` or `failed`. If the queue is down, the run is stored as
failed and the API returns 503. Start a Celery worker to run backtests. See
ADR 0018.

`apps.paper_trading` provides virtual accounts, market and limit orders, and
fills. The server prices orders from the latest stored candle close. Only long
positions are supported. Viewers can read accounts, positions and orders;
owners, admins and members can create accounts, place orders and cancel
pending orders. Celery Beat tries to fill pending limit orders each minute.
See ADR 0014.

A workspace can link a strategy version to a paper account for automatic
trading. When a new candle is ingested for the link's instrument and timeframe,
a Celery task runs the version through the sandbox and places a market order.
Signal 1 buys the link quantity; signal 0 or -1 closes the position. The link
is workspace-scoped, processes each candle once and stores the last error. See
ADR 0016.

Paper accounts support three optional risk limits: maximum order value,
maximum position value per instrument and a daily loss limit from UTC day-start
equity. A broken limit blocks new buys; sells still work to reduce risk. The
workspace kill switch pauses every automatic link at once. On resume, links
start from the newest stored candle so paused candles are not traded. See
ADR 0019.

Automatic links retry failed bars up to 3 attempts, keep concurrency failures
for a later retry and skip a bar after the attempt limit. Celery Beat runs a
catch-up task every minute to process candles missed while workers were down.
Each automatic order is unique per link and candle, so retries and duplicate
tasks cannot duplicate an order. See ADR 0020.

`apps.markets.adapters.BinanceSpotAdapter` is the first real provider adapter.
It reads public klines from the Binance Spot API. Example:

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

Adapter tests use saved sample responses in `backend/tests/fixtures/binance/`
and make no network calls.

Celery Beat runs `apps.markets.tasks.sync_binance_candles` every 15 minutes.
It refetches the last 2 days of `1h` and `1d` candles for each active Binance
instrument. Settings: `CELERY_BROKER_URL`, `MARKET_DATA_SYNC_TIMEFRAMES`,
`MARKET_DATA_SYNC_LOOKBACK`. To run the worker and Beat locally, start Redis,
then from `backend/`:

```powershell
celery -A config worker -l info
celery -A config beat -l info
```

On Windows, add `-P solo` to the worker command. Initial history for a new
instrument is loaded by hand with `ingest_from_adapter`.

`apps.analytics` is a plain Python package (NumPy, SciPy) with no Django models
and no database access. It provides returns (`simple_returns`, `log_returns`,
`cumulative_returns`, `equity_curve`), descriptive statistics, indicators
(`sma`, `ema`, `rsi`, `macd`, `bollinger_bands`) and risk metrics
(`max_drawdown`, `sharpe_ratio`, `sortino_ratio`, `calmar_ratio`). Functions
take lists, NumPy arrays or pandas Series and calculate in `float64`. Stored
prices and quantities stay `Decimal`. See ADR 0007 for the strategy sandbox
decision.

## Documentation

- [Architecture](documentation/architecture.md)
- [Database design](documentation/database.md)
- [Development conventions](documentation/conventions.md)
- [Decisions (ADRs)](documentation/decisions/)

## Milestones

| # | Milestone | Status |
| - | --------- | ------ |
| 1 | Architecture and technical specification | Done |
| 2 | Repository and Django initialization | Done |
| 3 | Workspace and authentication system | Done |
| 4 | Market instruments and data ingestion | Done |
| 5 | Mathematical strategy engine | Done (analytics library, strategy models, API, runner, run endpoint and sandbox image/harness) |
| 6 | Backtesting framework | Done (simulation engine, costs, metrics, API and dashboard page) |
| 7 | Paper trading engine | Done (accounts, orders, fills, positions, API and dashboard page) |
| 8 | Frontend dashboard and analytics | Done (strategies, backtests and paper trading pages) |
