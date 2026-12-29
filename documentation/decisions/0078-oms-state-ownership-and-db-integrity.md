# 0078 - OMS state ownership, idempotency conflicts and database integrity

## Status

Accepted (Phase 12 follow-up - reliability and correctness).

## Context

Paper order state was protected by convention rather than by the model:
`transition_order` in `apps.paper_trading.oms` was the only production path
that saved an existing `PaperOrder`, but any other `.save()` on a loaded
order (or on a `PaperFill`) silently persisted whatever fields were changed.
`place_order(client_order_id=...)` treated the client id as a lookup key
only: replaying the same id with a different instrument, side, quantity or
price returned the original order marked `idempotent_replay` instead of
reporting the conflict, so a buggy or reused client id could mask a lost
order. At the schema level, nothing stopped a `filled` order without a
`filled_at`, and nothing stopped a ledger row whose `balance_after` was
negative even though account cash is constrained non-negative.

## Decision

- **OMS state ownership.** `PaperOrder.save()` refuses to update an existing
  row unless the call comes from `transition_order`, which marks the order in
  a `ContextVar` for the duration of its single `save()` and restores the
  previous context afterwards. Inside that window only the OMS state columns
  `status`, `reject_reason`, `filled_at` and `updated_at` may be persisted;
  `transition_order(..., extra_update_fields=(...))` raises `ValueError` for
  any other field. Creating rows (manager `create()`, fixtures) is unchanged,
  and `reset_account` still deletes rows through the queryset.
  `PaperFill.save()` is now append-only, matching the other append-only
  paper models, so a recorded execution can never be rewritten through the
  ORM.
- **Filled orders always carry a fill time.** `transition_order` stamps
  `filled_at` on the first transition to `partially_filled` or `filled` when
  the caller has not set one, and the new check constraint
  `paper_order_filled_at_required` (`status != 'filled' OR filled_at IS NOT
  NULL`) rejects a filled row without a timestamp even through
  `QuerySet.update`. A data migration backfills `filled_at` from the latest
  fill (or `created_at`) for legacy filled orders before the constraint is
  added.
- **Non-negative ledger balances at the database.** The new check constraint
  `paper_ledger_non_negative_balance` (`balance_after >= 0`) backs the
  service-level rule in `apply_cash_movement` so a direct write cannot store
  a negative running balance.
- **`client_order_id` is a true idempotency key.** `place_order` now checks
  that a stored order found by `(account, client_order_id)` has the same
  order terms as the request: instrument, side, order type, quantity, limit
  price, stop price and expiry (aware timestamps compared as instants, so
  the same expiry sent in another offset matches). An identical retry still
  returns the original order with `idempotent_replay=True` and HTTP 200; a
  different payload under the same key raises a `ValidationError` on
  `client_order_id` (HTTP 400) and leaves the original order untouched. The
  same comparison runs in the early lookup and in the locked re-check inside
  the placement transaction, so a rival order that commits between the two
  is not silently accepted as a replay either.

Proof tests live in `backend/tests/test_paper_oms_ownership.py` (save guards,
transition field whitelist, append-only fills, identical replay, per-term
conflict variants, expiry handling, the locked-recheck path for both replay
and conflict, and API status codes) and `backend/tests/test_paper_db_integrity.py`
(each new and related constraint rejecting bad rows through ORM and
`QuerySet.update`; these also run on PostgreSQL 16 in the `backend-postgres`
CI job).

## Consequences

- Order history cannot be rewritten by accident: any future code that tries
  to `order.save()` outside `transition_order`, to persist a field that is
  not OMS state through it, or to update a fill raises immediately instead
  of corrupting the lifecycle silently. `QuerySet.update()` remains the
  deliberate escape hatch for tests and operators.
- Reusing a client order id for a different request now fails loudly rather
  than returning an unrelated order. Clients that relied on the old
  return-any-order behaviour must use a new id per distinct order.
- Databases enforce the filled-at and non-negative ledger invariants, so a
  migration repair or a manual SQL fix that violates them fails at write
  time. The backfill migration assumes legacy filled orders are the only
  rows missing `filled_at`.
- These are database and model invariants, not a substitute for
  reconciliation: a `QuerySet.update()` that keeps the constraints satisfied
  (for example changing a fill price) is still caught by
  `reconcile_paper_account` and the scheduled reconciliation guard.