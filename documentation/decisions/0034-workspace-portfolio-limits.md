# 0034 — Workspace portfolio limits

## Context

Per-account limits did not stop several paper accounts or strategy links from
building too much combined exposure in one workspace.

## Decision

Add `WorkspacePortfolioLimits` as a one-to-one row per workspace with optional
limits: `max_gross_exposure`, `max_net_exposure`, `max_instrument_exposure`,
`max_account_exposure`, `max_link_exposure` and `max_daily_loss`.

`apps.paper_trading.services` checks these limits before an order and again
inside the fill transaction while holding a workspace lock. Exposure includes
all paper accounts in the workspace. Instrument exposure is gross across
accounts. Account and link limits are allocation caps on absolute exposure.
Link limits apply only to orders placed by that link. Workspace daily loss adds
the per-account UTC day losses.

Orders that reduce or close the account's position in the instrument always
pass. Orders that increase risk are blocked with field keys such as
`portfolio_gross`, `portfolio_net`, `portfolio_instrument`,
`portfolio_account`, `portfolio_link` or `portfolio_daily_loss`.

`GET` and `PATCH /api/v1/workspaces/{workspace_id}/paper/portfolio/` return
limits and current exposures and let writers change limits. Every change is
audited as `workspace.portfolio_limits_updated`.

## Consequences

Risk is controlled at workspace level without changing the existing
per-account limits. Limits affect new risk only; existing positions are not
force-closed. A workspace row lock serializes fills so two workers cannot
both pass the same remaining exposure.
