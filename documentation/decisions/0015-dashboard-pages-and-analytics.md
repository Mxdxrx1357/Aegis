# ADR 0015: Dashboard Pages and Analytics Display

## Status

Accepted (milestone 8).

## Context

Milestone 8 adds dashboard pages beyond the strategies editor. Users need to
submit backtests, read performance metrics and an equity curve, and manage
paper accounts and orders from the same Next.js app. The existing strategies
page already signs in through the session API and proxies `/api/v1` to
Django (ADR 0012).

## Decision

1. **Three pages under one app.**
   - `/` is the strategies page (workspace, strategy and version list, create
     version, run version).
   - `/backtests` submits a backtest, lists runs in the workspace and shows
     metrics, a simple SVG equity curve and the trade table for the selected
     run.
   - `/paper` lists paper accounts with cash/equity, creates accounts, shows
     positions, places market or limit orders, lists orders with fills and
     cancels pending orders.
   - A shared header links the three pages. Shared `useSession`, `AppHeader`
     and `SignInCard` components keep sign-in behaviour in one place.

2. **Server computes, client displays.**
   - Backtest metrics and the equity curve come from the backend analytics
     package. The browser only formats numbers for display.
   - Instruments, strategies, versions and workspaces load through the same
     session-based REST API. The instrument list follows DRF pagination pages
     until `next` is null.

3. **Limits.**
   - No chart library is added. The equity curve is a small inline SVG
     polyline, so the frontend keeps its small dependency set.
   - Datetime inputs are local browser times converted to ISO 8601 UTC before
     submission.
   - Real strategy runs still need the Docker sandbox image. Without Docker
     the pages show the API's generic 502 message.

## Consequences

- The frontend build has three static routes: `/`, `/backtests`, `/paper`.
- New pages follow the same `features/<domain>` layout: `types.ts`, `api.ts`
  and a client page component.
- More views (research analytics, portfolio dashboards, live updates) can
  reuse the session hook, header and API helper.
