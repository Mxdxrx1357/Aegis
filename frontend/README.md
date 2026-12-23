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
bun run e2e        # Playwright browser tests
```

To build the static export used by the desktop `.exe`, set
`AEGIS_STATIC_EXPORT=1`:

```powershell
$env:AEGIS_STATIC_EXPORT = "1"
bun run build      # writes static files to out/
```

The desktop backend serves `out/`, so no Next.js server is needed in the
desktop app.

`npm run <script>` works the same way where Node.js is installed.

## Layout

- `app/` for routes and layouts (`/`, `/backtests`, `/paper`, `/operations`,
  `/reset-password`),
- `components/` for reusable UI (`AppHeader`, `SignInCard`),
- `features/` for feature modules (`strategies/`, `backtesting/`, `paper/`,
  `operations/`, `accounts/`),
- `hooks/` for shared React hooks (`useSession`),
- `lib/` for API clients and utilities.

## Pages

The pages share one session through `useSession` and one navigation header:

- Sign-in card: signs in or creates a new account, and links to password reset.
- `/` (Strategies): creates a workspace and strategies, lists versions,
  creates a new strategy version and runs the selected version through the
  run endpoint.
- `/backtests`: submits a backtest for a strategy version, instrument,
  timeframe and date range, lists runs, and shows metrics, an SVG equity
  curve, trades and a CSV trade download for the selected run.
- `/paper`: creates paper accounts with fee and slippage settings, shows
  cash, equity, an SVG equity history chart and long or short positions,
  sets risk limits, controls the workspace kill switch, places market or
  limit orders, lists orders with fills, cancels pending orders and links
  strategy versions.
- `/operations`: lists workspace alerts (filter by open, resolved or all),
  resolves alerts and shows the recent audit log.
- `/reset-password`: requests a password reset email and sets a new password
  from a reset link.

Real strategy runs need the Docker sandbox image
(`infrastructure/docker/sandbox/`). Without Docker the pages show the
server's generic sandbox error. Automatic paper links use the real-time
Binance stream worker plus Celery. See ADRs 0012, 0013, 0014, 0015, 0025,
0026, 0027, 0028 and 0029.

## Browser tests

Playwright tests live in `e2e/`. They run against a migrated and seeded backend
(`python manage.py seed_demo`) and the Next.js dev or production server. See
the root README for commands. CI runs them in a separate job.
