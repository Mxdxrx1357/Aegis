# 0031 — Per-link performance and backtest comparison

## Context

Paper strategy links placed orders, but users could not see a link's own
performance or compare it with a backtest using the same configuration.

## Decision

Add `apps.paper_trading.performance` and
`GET /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/strategies/{link_id}/performance/`.

Paper metrics use only fills from orders placed by that link. The capital
base is `link.quantity * first reference price`. Metrics include total
return, final PnL, fees, slippage cost against the source candle close,
turnover, trade count, max drawdown from the marked-to-market equity curve
and that curve itself.

A matching backtest is a completed run in the same workspace with the same
strategy version, instrument, timeframe, parameters, fee rate and slippage.
A run that covers the paper activity period is preferred. The response returns
paper metrics, backtest metrics and differences for return, drawdown, fees,
slippage and trade count. Missing matches return `matched: false`.

## Consequences

Fixed-size links have a stable return and drawdown denominator. Comparisons
are like-for-like only when parameters and costs match. Stored paper fills do
not change, so the calculation can be added without a new snapshot table.
