# 0068 - Paper order lifecycle and risk-decision metrics

## Status

Accepted (M7 - Phase 10 analytics and observability).

## Context

Phase 10 asks for order lifecycle metrics and risk events so an operator can
see how paper trading behaves without opening the dashboard. The paper
trading engine already records orders with a lifecycle status, fills, an
append-only `PaperRiskDecision` log for each placement or fill risk check, and
`PaperExecutionAnomaly` rows from reconciliation. None of that was in
`/metrics/`; the backtest, alert and sandbox gauges were the only trading
signals.

## Decision

`/metrics/` gains a `_paper_gauges()` section, read from the database at
scrape time and isolated per block so one failing query does not drop the rest
of the scrape.

1. **`aegis_paper_orders{status="..."}`** is the current number of paper
   orders by lifecycle status (`pending`, `partially_filled`, `filled`,
   `cancelled`, `rejected`, `expired`). Every status is emitted, including
   zero counts, so a dashboard never has to guess whether a series is missing
   or truly zero.
2. **`aegis_paper_risk_decisions_24h{stage,outcome}`** counts
   `PaperRiskDecision` rows created in the last 24 hours for every
   `stage` (`placement`, `fill`) and `outcome` (`allowed`, `blocked`)
   pair, again including zeros. A rise in blocked placement decisions is the
   first sign that risk limits are firing.
3. **`aegis_paper_order_fills_24h`** and
   **`aegis_paper_order_fill_latency_seconds_avg`** count orders that reached
   `filled` in the last 24 hours and the mean wall-clock time from order
   creation to `filled_at`. The average is zero when there were no fills.
   The duration is computed in Python from `created_at` and `filled_at`
   because SQLite and PostgreSQL subtract timestamps differently.
4. **`aegis_paper_execution_anomalies_24h`** counts execution anomalies
   recorded in the last 24 hours.

All labels come from fixed model choices, so metric cardinality stays bounded
and no workspace or account identifiers appear. The window is a fixed 24
hours, matching the existing `aegis_sandbox_runs_24h` gauge.

## Consequences

- Dashboards and alert rules can show order backlog (pending and partially
  filled orders), fill throughput, time to fill, risk blocks and execution
  anomalies over time.
- The fill latency average is wall-clock from creation, so it includes a
  deliberate account fill delay and the time a resting limit order waited to
  cross. It is best read as a per-account-configuration trend rather than as
  venue latency; market-data feed latency has its own gauges (ADR 0067).
- A mean is not a percentile. If tail latency becomes important, a separate
  histogram (or bucketed gauges) can be added without changing these names.
- The fill latency query loads `created_at` and `filled_at` for orders filled
  in the last day only; the other blocks are grouped counts.
