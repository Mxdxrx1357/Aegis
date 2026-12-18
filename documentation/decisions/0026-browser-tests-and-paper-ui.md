# 0026 — Browser tests and paper UI updates

## Context

The dashboard had no automated browser tests. UI regressions could pass
typecheck and build. Users also needed to see paper account equity history
and enter slippage when they create an account. New users had no UI to create
a workspace or strategy.

## Decision

- Add Playwright with Chromium to `frontend/`. Tests live in `frontend/e2e/`.
- The browser test suite runs against a migrated and seeded backend
  (`python manage.py seed_demo`) and the Next.js server.
- Cover these flows:
  - sign up through the sign-in card, create a workspace, create a strategy
    and add its first version,
  - sign in as the demo user, toggle the kill switch, check the equity history
    chart, and place a paper order,
  - open a completed backtest run and see the extra analysis metrics.
- The paper page reads `GET .../paper/accounts/{id}/equity-history/` and draws
  a simple SVG line chart. The new account form sends `slippage_bps`.
- Add small UI forms for creating a workspace and a strategy, and a signup
  toggle in the sign-in card.
- CI adds a separate `e2e` job. It uses SQLite, seeds demo data, starts Django
  and Next.js, installs Chromium and runs `bunx playwright test`.
- `seed_demo` now also creates a completed backtest run and three daily equity
  snapshots so the pages show real data.

## Consequences

- Browser tests need no Redis, Celery or Docker sandbox.
- The E2E job is slower than the unit jobs. On failure it uploads the
  Playwright report as an artifact.
- Signup uses the existing API rate limit. Repeated local runs can reach the
  signup limit and must wait for the window to reset.
