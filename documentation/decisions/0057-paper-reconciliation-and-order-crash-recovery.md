# 0057 - Paper reconciliation and order crash recovery

## Status

Accepted (M4 · Complete simulated OMS).

## Context

ADR 0056 added an append-only lifecycle event log to simulated paper
orders. The account reconciliation endpoint still compared only stored cash
with fill history, and it listed any pending, rejected or cancelled order as
an issue, so a healthy account with an open limit order did not reconcile
cleanly. Nothing checked whether an order's status agreed with its fills or
whether its event log matched both. Orders created before migration
`paper_trading.0012` had no events at all, so upgrading would have left
every existing order without a reconstructable lifecycle.

The M4 exit criterion requires orders, fills, positions and balances to stay
consistent through retries, failures and restarts.

## Decision

1. **Order-aware reconciliation.** `reconcile_paper_account` now inspects
   every account order with its fills and events. It flags an order when
   fills exceed the order quantity, when a pending order already has fills,
   when a partially filled, filled, rejected, cancelled or expired order's
   filled quantity contradicts its status, or when a cancelled or expired
   order is already fully filled. Clean pending, partially filled, filled,
   cancelled, rejected and expired orders are counted in the response
   (`open_orders`, `partially_filled_orders`, `filled_orders`,
   `rejected_orders`, `cancelled_orders`, `expired_orders`) rather than
   reported as defects. `pending_orders` is kept and now equals the open
   order count (pending plus partially filled).

2. **Event-log verification.** For each order the report requires the first
   four events to be `created`, `validated`, `submitted` and
   `acknowledged`, contiguous sequences `1..N`, a final event whose
   `to_status` matches the order status, and fill events whose quantity
   total and count match the stored fills. Missing events and each
   inconsistency are returned as per-order entries in `order_issues`
   (`order_id`, `code`, `detail`). Top-level `issues` lists only
   defect categories: `cash_mismatch` plus sorted unique order categories
   such as `order_fill_mismatch`, `missing_event_log`,
   `event_lifecycle_mismatch`, `event_sequence_gap`,
   `event_status_mismatch` and `fill_event_mismatch`. `ok` is true only
   when `issues` is empty; positions, stored and computed cash and the
   original counters remain in the response.

3. **Legacy event backfill.** Migration `paper_trading.0013` runs a data
   backfill over orders with no events. It reconstructs `created` through
   `acknowledged`, replays each stored fill as a `partially_filled` or
   `filled` event with its quantity, price and fee, and appends the stored
   terminal status when it differs from the last fill state. Backfilled
   events carry the reason `Backfilled from legacy order state.` and keep
   the original order and fill timestamps. Genuinely inconsistent legacy
   orders keep their mismatch and are still reported by reconciliation.

4. **Crash and restart safety.** Order placement, cancellation and each
   order step in `process_pending_orders` already run inside
   `transaction.atomic()`. Fault-injection tests now fail
   `transition_order` after cash, fill or status writes and confirm the
   whole step rolls back: no partial order, fill, event, cash change or
   audit entry survives. Retrying the same `client_order_id`, cancellation,
   fill pass or expiry pass then produces exactly one consistent result,
   and a repeated pending-order pass is a no-op.

## Consequences

- A healthy paper account reconciles cleanly regardless of how many open or
  terminal orders it has; only real cash, fill, status or event
  inconsistencies make `ok` false and are explained per order.
- The reconciliation response is larger and adds fields; existing keys and
  the frontend money metrics keep working. Manual cash adjustments still
  appear as `cash_mismatch`.
- Upgrading databases backfill lifecycle events for pre-0012 orders in place.
  The backfill only runs for orders without events and is safe to rerun.
- Direct ORM edits can still corrupt orders; reconciliation is the check
  that detects it, while service functions remain the supported write path.
