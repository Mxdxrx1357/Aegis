# 0076 - Scheduled paper reconciliation with automatic halt and resume

## Status

Accepted (Phase 12 follow-up - reliability and correctness).

## Context

Paper accounts were reconciled only when someone asked: the account
reconciliation endpoint, `python manage.py verify_integrity` across every
account, and `python manage.py replay_journal --verify` against the unified
event journal (ADR 0075). A mismatch caused by a crash, a bug or a direct ORM
edit that bypassed the services (for example `QuerySet.update` changing cash
or a fill) stayed visible only to an operator who ran one of those checks,
while automatic strategy links kept trading the account.

## Decision

Add `evaluate_paper_reconciliation` in `apps.paper_trading.integrity` and
a Celery Beat task `apps.paper_trading.tasks.reconcile_paper_accounts` that
runs it every five minutes on the default (trading) queue:

- **What is checked.** Every active paper account is checked with the
  existing `reconcile_paper_account` (stored cash against orders, fills and
  the cash ledger) and with `compare_journal_to_database` (journal-derived
  order and account state against the stored tables). The union of the issue
  codes is the mismatch.
- **Legacy accounts.** An account with no journal history at all
  (`account_not_journaled`, for example development data created before the
  journal existed) is checked only by the stored-table reconciliation. Once an
  account has any journal history, every journal difference counts, including
  an order that was created without a journal event.
- **Automatic halt.** An active account with a mismatch that is not already
  paused is auto-paused through the same path as other safety pauses, with
  the reason `Paused by reconciliation mismatch: <sorted issue codes>`.
  That writes `paper_account.auto_paused` to the audit log and opens a
  `safety_pause` alert for the account. As with every safety pause, new risk
  orders are blocked and the account's links are skipped while closing or
  reducing orders still pass. If the issue codes change while the account
  stays mismatched, the stored reason is updated to the current codes.
- **No override of other pauses.** An account paused manually (account kill
  switch) or auto-paused for another reason keeps its state and reason; the
  reconciliation check reports it but does not replace the pause.
- **Automatic resume.** When an account auto-paused with the reconciliation
  reason reconciles cleanly again, the pause is cleared through the regular
  auto-resume path: `paper_account.auto_resumed` is audited, the account's
  safety-pause alert is resolved and its active links move to the newest
  stored candle so the halted window is not traded. Safety pauses for the
  workspace are then evaluated immediately, so an account that also breaches
  its daily-loss or drawdown limit is paused again under that reason instead
  of trading for up to a minute.
- **Report.** The function returns counts (`checked`, `clean`,
  `with_issues`, `paused`, `resumed`, `ok`) and one entry per account
  with its issue codes and the action taken (`clean`, `paused`, `halted`,
  `resumed`, `manual_pause`, `already_paused`), so the scheduled job
  ledger keeps the last result. `workspace` limits the check to one tenant
  and `now` fixes the clock for tests.

## Consequences

A paper account that disagrees with its own orders, fills, ledger or journal
halts itself within one scheduling interval and resumes only after the data
reconciles cleanly again, with audit events and alerts for both transitions.
The journal now takes part in a live safety control rather than only in
manual verification.

The check is periodic, not transactional: a mismatch is caught on the next
run (up to five minutes), and risk limits still evaluate on every order in
between. Only active accounts are checked; archived accounts are not paused
and are left to the explicit commands. Auto-resume trusts a clean
reconciliation, so an operator who repairs the data by rewriting the
mismatching rows without recording why will see the account resume; the audit
log still holds the pause and resume history. Like the other safety pauses,
this is a guard against defects and drift, not a seal against direct database
access.
