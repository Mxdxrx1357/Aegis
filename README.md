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
│   │   ├── accounts/        Authentication (milestone 3, models done)
│   │   ├── workspaces/      Tenancy and permissions (milestone 3, models done)
│   │   ├── markets/         Instruments and historical candles (milestone 4)
│   │   ├── strategies/      Strategy metadata and immutable versions (milestone 5, models done)
│   │   ├── backtesting/     Historical simulation (milestone 6)
│   │   ├── paper_trading/   Virtual order execution (milestone 7)
│   │   ├── portfolios/      Portfolio composition
│   │   └── analytics/       Quantitative research engine
│   ├── tests/
│   ├── manage.py
│   └── pytest.ini
├── frontend/                Next.js + TypeScript (milestone 8)
├── infrastructure/docker/   Docker assets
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

Login is rate limited per IP address and per email address. Signup is rate
limited per IP address. Candle reads are rate limited per user. Rates are in
`REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`.

Market data is shared: any signed-in user can read instruments and candles.
Ingestion is a service call (`apps.markets.ingestion.ingest_candles` or
`ingest_from_adapter`).

Workspace-scoped endpoints return 404 when the caller is not a member of the
workspace. Viewers can read. Owners, admins and members can create strategies
and versions. Strategy versions have no update or delete endpoints.

`apps.strategies.runner` defines the `StrategyRunner` interface and
`run_strategy_version`. Inputs (code, positive prices, JSON parameters) and
outputs (`{"signals": [-1, 0, 1, ...]}` with one entry per price) are checked
before and after a run. `DockerSandboxRunner` in `apps.strategies.sandbox`
runs the version in a Docker container with no network. Tests use
`FakeStrategyRunner` and never run strategy code. See ADR 0007 and ADR 0010.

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
| 5 | Mathematical strategy engine | In progress (analytics library, isolation ADR, strategy models, API and runner interface done; sandbox image pending) |
| 6 | Backtesting framework | Pending |
| 7 | Paper trading engine | Pending |
| 8 | Frontend dashboard and analytics | Pending |
