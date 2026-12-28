# 0058 - Append-only paper cash ledger

## Status

Accepted (M5 · Enforce risk and portfolio integrity).

## Context

Paper account cash was a single stored balance on `PaperAccount` that was
updated in place on fills and manual adjustments. Nothing recorded how the
balance reached its current value, so reconciliation could only recompute
cash from fills and flag any manual adjustment as a mismatch, and a corrupted
or skipped cash write could only be noticed when the totals disagreed.

The M5 exit criterion asks for consistent account state through limits,
ledgers and reconciliation. A per-account cash ledger gives every cash change
an ordered, inspectable record and makes stored balances verifiable.

## Decision

1. **Append-only ledger.** New model `PaperLedgerEntry` stores one row per
   cash movement on a paper account: a per-account `sequence` starting at 1,
   `entry_type` (`initial_deposit`, `trade` or `adjustment`), the signed
   `amount`, the `balance_after` the movement, `fee`, optional
   `quantity` and `price`, optional `order` and one-to-one `fill`
   links, an optional `reason`, `created_by` and `created_at`.
   Database constraints enforce unique positive sequences per account, valid
   entry types and non-negative fees. `save()` refuses updates to existing
   rows. Rows are deleted only when an account is reset or deleted.

2. **Ledger helpers and atomic wiring.** `apps.paper_trading.ledger`
   provides `record_initial_deposit` and `apply_cash_movement`. Both expect
   callers to hold the account row lock inside a transaction. A movement
   quantizes the amount, rejects zero amounts, raises a validation error when
   the resulting balance would be negative, updates `account.cash` and
   appends the next ledger row. `create_account` and `clone_account` record the
   opening deposit, each fill records one `trade` entry linked to its order and
   fill, `adjust_account_cash` records an `adjustment` with its reason and
   actor, and `reset_account` deletes the account's entries before recording
   a fresh initial deposit. Because a fill, its ledger entry and the order
   status change share one transaction, a failed ledger write rolls back the
   fill and cash change, and retrying does not duplicate rows.

3. **Legacy backfill.** Migration `paper_trading.0014` creates the model and
   backfills accounts that have no ledger entries: an opening deposit at the
   account creation time, one `trade` entry per stored fill ordered by fill
   time, and a final `adjustment` for any difference between stored cash and
   the reconstructed balance, with reason
   `Backfilled cash adjustment from legacy balance.` The backfill is
   idempotent and leaves consistent accounts reconciling cleanly.

4. **Ledger-aware reconciliation.** `reconcile_paper_account` now computes
   `computed_cash` as the sum of ledger amounts and compares it with stored
   cash. It returns `ledger_entry_count`, `net_adjustments` (sum of
   adjustment entries) and per-entry `ledger_issues` (`code`, `detail`).
   Checks cover a missing ledger, sequence gaps, an opening deposit that is
   missing, duplicated or differs from `initial_cash`, running balances that
   disagree with `balance_after`, and trade entries that are unlinked or do
   not match their fill's order, side, quantity, price, fee or amount. Top-level
   `issues` adds `missing_ledger` and `ledger_mismatch` alongside the
   existing cash and order categories; `ok` is still true only when no issue
   is present. Existing keys are preserved.

5. **Read-only ledger API.** `GET .../paper/accounts/{account_id}/ledger/`
   lists the account's ledger entries in sequence order for any workspace
   member, including viewers; non-members receive 404. Entries are not
   writable through the API.

6. **Day-start equity.** The daily-loss check keeps computing starting cash
   from fills before the UTC day boundary and adds recorded manual
   adjustments created before that boundary. Existing daily-loss behaviour and
   tests are unchanged.

## Consequences

- Cash on a paper account is explainable line by line, and a clean account
  now also reconciles cleanly after manual adjustments instead of reporting
  `cash_mismatch`. Stored-cash tampering is still detected.
- Ledger rows grow with fills and adjustments per account; queries for one
  account use the `(account, sequence)` index.
- Direct ORM writes can still bypass append-only protection (for example
  `QuerySet.update`); reconciliation detects the resulting inconsistencies
  and service functions remain the supported write path.
- Upgrading databases reconstructs history for existing accounts in place;
  accounts created directly through the ORM outside the services have no
  opening deposit until restored or reconciled.
