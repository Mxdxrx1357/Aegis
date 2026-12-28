# 0056 - Simulated order lifecycle event log

## Status

Accepted (M4 · Complete simulated OMS).

## Context

Phase 4 built the quantitative engine. Phase 5 requires a proper simulated
order-management system: validation, a state machine, persistence, simulated
acknowledgements, partial fills, cancellation, rejection, execution records,
duplicate prevention, retry handling, order-event history and reconciliation.

The paper trading module already stored orders, fills and cash movements,
used `client_order_id` for idempotent placement and derived positions from
fills. Order status was updated directly in several places, however, and
nothing recorded how an order reached its current status. An operator or
verification job could not reconstruct the sequence of acknowledgement,
partial fill, rejection, cancellation or expiry events.

## Decision

1. **Append-only event history.** New `PaperOrderEvent` rows belong to one
   `PaperOrder` and store a 1-based `sequence`, `event_type`
   (`created`, `validated`, `submitted`, `acknowledged`,
   `partially_filled`, `filled`, `rejected`, `cancelled`,
   `expired`), `from_status`, `to_status`, an optional `reason`,
   fill details (`fill_quantity`, `price`, `fee`) and a UTC timestamp.
   A unique constraint enforces one row per order and sequence, check
   constraints enforce positive sequences and fill quantities and a known
   event type, and the model refuses updates after insert. Events cascade
   only when their order is deleted with its account.

2. **Explicit state machine.** `apps.paper_trading.oms` defines the allowed
   transitions. `pending` and `partially_filled` may move to
   `partially_filled`, `filled`, `cancelled`, `rejected` or
   `expired`; `filled`, `cancelled`, `rejected` and `expired` are
   terminal. Every status change goes through `transition_order`, which
   validates the transition, updates the order and appends the matching
   event in the same transaction. `PaperOrder.Status` gains `expired`.

3. **Simulated acceptance lifecycle.** Placing any stored order records
   `created`, `validated`, `submitted` and `acknowledged` before any
   immediate fill. Market, crossing limit and triggered stop fills then
   append `partially_filled` or `filled` with the executed quantity,
   price and fee. Crossing limit and stop orders that fail their fill checks
   are stored as `rejected` with a `rejected` event and the reason. A
   failure during input validation still raises before any order or event is
   stored.

4. **Cancellation and expiry.** `cancel_order` accepts `pending` orders
   and the unfilled remainder of `partially_filled` orders and records a
   `cancelled` event. Orders may set an optional timezone-aware future
   `expires_at` at placement. `process_pending_orders` expires any open
   order whose `expires_at` has passed (including the remainder of a
   partial fill), records an `expired` event with reason `expires_at` and
   audits `paper_order.expired`. Expired orders cannot be cancelled or
   filled later.

5. **Duplicate prevention and retries.** Replaying a `client_order_id`
   returns the stored order without adding fills or events. Pending-order
   processing locks the order, only considers open statuses and is a no-op
   once the order is terminal, so repeated workers or restarts cannot append
   duplicate fill events. Sequence numbers are assigned from the locked
   order's current maximum and protected by the unique constraint.

6. **API.** `POST .../orders/` accepts optional `expires_at`. Order
   responses now include `expires_at` and the ordered `events` list, and
   `GET .../orders/{order_id}/` returns one order with its fills and
   lifecycle events. Existing membership and write-role permissions apply;
   viewers can read the detail endpoint.

## Consequences

- Every order placed or advanced through the paper trading services has a
  replayable lifecycle from `created` to its terminal status, while the
  latest status on `PaperOrder` remains the fast filter used by existing
  queries.
- Migration `paper_trading.0012` adds the event table, `expires_at` and
  the `expired` status constraint. Existing orders start with no events and
  gain them from their next service transition.
- Order responses are larger because they embed events; the list endpoint
  prefetches them to avoid per-order queries.
- Direct ORM writes can still bypass the state machine; service functions
  remain the supported write path. Balance/position reconciliation against
  the event log and crash/restart fault tests are follow-up M4 slices.
