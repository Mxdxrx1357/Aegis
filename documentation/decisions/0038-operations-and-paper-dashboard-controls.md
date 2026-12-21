# 0038 — Operations and paper dashboard controls

## Context

Risk limits, alert settings, link performance, the matching backtest
comparison, data quality and runner health were available only through the
API. Users could not use them from the dashboard.

## Decision

Add screens to the existing pages:

- `/operations` gets an alert settings form for email, webhook, quiet hours,
  minimum severity per channel and a test-send action. It also gets an alert
  deliveries table with filters, a runner health card with recent run counts
  and quotas, and a per-market data quality card.
- `/paper` gets workspace portfolio limit controls and current exposures from
  the portfolio endpoint. It shows per-link paper performance with fees,
  slippage cost, drawdown and a side-by-side matching backtest comparison. It
  adds an account kill switch and resume button, and shows automatic link
  pause reasons with a resume action.

Runner health is served by
`GET /api/v1/workspaces/{workspace_id}/runner-health/`. It reports direct or
service mode, a live `/healthz` check when the runner service is configured,
24-hour run counts and recent runs. Availability is limited to workspace
members.

Playwright browser tests in `frontend/e2e/flows.spec.ts` cover the settings
form, test send, deliveries table, runner health, market quality, portfolio
limits and exposures, link performance and account pause/resume. Backend API
tests cover the same endpoints and permissions.

## Consequences

Users can operate the new controls without calling the API. The runner health
check makes one short outbound request to the runner service when it is
configured. The screens stay within the existing pages, so no new navigation
items are needed.
