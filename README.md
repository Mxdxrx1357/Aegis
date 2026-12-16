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
│   │   ├── accounts/        Authentication (milestone 3)
│   │   ├── workspaces/      Tenancy and permissions (milestone 3)
│   │   ├── markets/         Instruments and historical candles (milestone 4)
│   │   ├── strategies/      Strategy metadata and versions (milestone 5)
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
| 3 | Workspace and authentication system | Next |
| 4 | Market instruments and data ingestion | In progress (models done) |
| 5 | Mathematical strategy engine | Pending |
| 6 | Backtesting framework | Pending |
| 7 | Paper trading engine | Pending |
| 8 | Frontend dashboard and analytics | Pending |
