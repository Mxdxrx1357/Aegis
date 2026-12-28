# 0061 - Paper execution anomaly detection

## Status

Accepted (M5 · Enforce risk and portfolio integrity).

## Context

Paper fills are written by the simulated OMS together with order lifecycle
events, ledger entries and cash movements. `reconcile_paper_account` can
report order and ledger defects on request, but nothing watched execution
records continuously, raised an alert when a fill contradicted its order or
paused a strategy whose orders were executing anomalously. Phase 6 lists
execution anomaly detection and strategy suspension, with risk events
recorded.

## Decision

1. **Append-only anomaly log.** New model `PaperExecutionAnomaly` records
   one row per defect: the account (`CASCADE`), optional strategy link,
   order, fill and instrument (`SET_NULL`), `code`, `detail`, a `context`
   snapshot of the measured values and `created_at`. Codes are
   `fill_in_future`, `fill_before_order`, `fill_after_close`, `overfill`,
   `limit_price_mismatch`, `fee_mismatch`, `incomplete_fill` and
   `non_positive_amount`. Fill-scoped rows are unique per fill and code;
   order-scoped rows (with no fill) are unique per order and code, so
   re-scanning never duplicates a row. `save()` refuses updates. Migration
   `paper_trading.0017` adds the table.

2. **Deterministic scan.** `evaluate_paper_execution_anomalies(workspace=`,
   `account=, now=)` scans fills from the last 24 hours (with no upper bound,
   so future-dated fills are included) and fills of orders created in that
   window, with a five-second clock tolerance. Fill checks:
   `fill_in_future` (timestamp after the scan time), `fill_before_order`
   (before the order was created), `fill_after_close` (after the earliest
   terminal lifecycle event among filled, rejected, cancelled and expired),
   `limit_price_mismatch` (limit-order fill price differs from the limit
   price), `fee_mismatch` (fee differs from quantity × price × account fee
   rate rounded to money precision) and `non_positive_amount`. Order checks
   use the sum of all fills: `overfill` above the order quantity and
   `incomplete_fill` when a filled order's fills total less than its
   quantity. Clean fills and partial fills within quantity raise nothing.

3. **Alerts, audit and suspension.** Each newly recorded anomaly contributes
   to one `execution_anomaly` alert per account (source type
   `paper_account`, severity critical) listing the codes and details, and an
   audit event `paper_account.execution_anomaly` with the codes and count.
   Strategy links whose orders produced new anomalies are auto-paused with
   the reason `Paused by execution anomaly: <codes>` and a
   `safety_pause` alert for the link. That pause is manual-resume only: the
   safety-pause sweep does not auto-resume it, and a later anomaly on the
   same link replaces the reason and refreshes the alert. Accounts are not
   paused by this detector.

4. **Alert kind and API.** `Alert.Kind.EXECUTION_ANOMALY` ("Execution
   anomaly", severity critical) is added in migration `workspaces.0028`,
   the operations frontend labels it, and new read-only
   `GET .../paper/execution-anomalies/` lists anomalies newest first with
   `account_id`, `link_id`, `code` and `limit` (default 100, clamped to
   1 to 500) filters. Any workspace member, including viewers, may read;
   non-members get 404 and invalid filters get 400.

5. **Scheduled scan.** Celery task
   `apps.paper_trading.tasks.evaluate_paper_execution_anomalies` runs every
   five minutes and returns the number of new anomalies.

## Consequences

- Tampered or corrupted fills and orders surface within one scan interval
  as a critical alert, an audit row and a link pause instead of waiting for
  a manual reconciliation.
- The detector only reads execution records; it does not modify fills,
  orders or the ledger.
- Scans cover a fixed 24-hour lookback, so a defect on records older than
  the window is only found if a scan ran while they were still inside it.
  Anomaly rows persist until the account is deleted; anomalies already
  recorded stay even if the underlying fill is corrected later.
- `non_positive_amount` is defensive: database check constraints already
  reject non-positive fill quantities or prices and negative fees.
- The detector catches deterministic integrity defects, not trade-strategy
  oddities such as unusually large or repeated orders.
