# Aegis Frontend

Next.js (App Router) + React + TypeScript dashboard.

## Start locally

Start the Django backend on `127.0.0.1:8000` first. Then from `frontend/`:

```powershell
bun install
bun run dev
```

Open `http://127.0.0.1:3000`. The Next.js server forwards `/api/v1/*` to
Django, so the session cookie works without CORS. Set `AEGIS_API_URL` to use
another backend address.

Other scripts:

```powershell
bun run build      # type-check and production build
bun run start      # serve the production build on 127.0.0.1:3000
bun run typecheck  # TypeScript only
```

`npm run <script>` works the same way where Node.js is installed.

## Layout

- `app/` for routes and layouts (`/`, `/backtests`, `/paper`),
- `components/` for reusable UI (`AppHeader`, `SignInCard`),
- `features/` for feature modules (`strategies/`, `backtesting/`, `paper/`),
- `hooks/` for shared React hooks (`useSession`),
- `lib/` for API clients and utilities.

## Pages

The pages share one session through `useSession` and one navigation header:

- `/` (Strategies): lists strategies and versions for a workspace, creates a
  new strategy version and runs the selected version through the run endpoint.
- `/backtests`: submits a backtest for a strategy version, instrument,
  timeframe and date range, lists runs, and shows metrics, an SVG equity
  curve and trades for the selected run.
- `/paper`: lists paper accounts and creates one, shows cash, equity and
  positions, places market or limit orders, lists orders with fills and
  cancels pending orders.

Real strategy runs need the Docker sandbox image
(`infrastructure/docker/sandbox/`). Without Docker the pages show the
server's generic sandbox error. See ADRs 0012, 0013, 0014 and 0015.
