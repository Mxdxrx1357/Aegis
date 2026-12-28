# 0062 - Paper incident timeline includes risk and execution alerts

## Status

Accepted (M5 · Enforce risk and portfolio integrity).

## Context

`GET .../paper/incidents/` merges paper alerts and paper audit events into
one newest-first timeline for an incident review. It only listed alerts of
kind safety pause, data quality, link failure and backtest drift. Risk-limit
alerts raised for rejected orders (source type `paper_order`) and accounts
with material stress loss (source type `paper_account`), and the new
execution-anomaly alerts, never appeared, so the timeline missed exactly the
risk events Phase 6 asks to record. In addition, filtering by account
included every strategy link in the workspace instead of the links of that
account, and audit events for the account's orders were not matched by the
account filter.

## Decision

1. **Alert kinds.** The timeline now includes `risk_limit` and
   `execution_anomaly` alerts in addition to safety pauses, data quality,
   link failures and backtest drift. Worker-lag, test and broker alerts stay
   out.

2. **Order-sourced alerts.** Alerts with source type `paper_order` are
   matched through the order's account and, for the link filter, through the
   order's `source_link`. They appear when filtering by the account or
   link that owns the rejected order and in the unfiltered workspace
   timeline.

3. **Account scope.** Filtering by `account_id` now covers the account's
   own alerts, alerts of strategy links that belong to that account (not
   every link in the workspace) and alerts on that account's orders. Audit
   events follow the same scope: the account, its links and its orders.

4. **Link scope.** Filtering by `link_id` covers the link's own alerts and
   alerts on orders the link placed. Audit events follow: the link's audit
   rows and audit rows of orders placed by the link.

5. **Invalid filters.** A non-UUID `account_id` or `link_id` returns an
   empty timeline instead of failing, matching the previous "unknown id has
   no events" behaviour. Ordering, the default limit of 100 and the 1 to 200
   clamp are unchanged.

## Consequences

- Risk-limit rejects, stress-loss alerts, execution anomalies and the
  matching order audit rows show up in the incident timeline next to safety
  pauses and link failures.
- Account-scoped timelines no longer leak alerts from links of other
  accounts in the same workspace.
- Each alert and audit row is still fetched up to the requested limit before
  the merge, so a very noisy source can crowd out others at small limits.
