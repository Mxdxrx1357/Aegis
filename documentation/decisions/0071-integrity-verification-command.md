# 0071 - Global paper-trading data integrity check

## Status

Accepted (Phase 11 - Reliability, security and disaster recovery).

## Context

``reconcile_paper_account`` compares one paper account's stored cash, orders,
fills and event log with its cash ledger, and the API exposes it per account
(`GET .../paper/accounts/<id>/reconciliation/`). After a restore, a crash or a
suspicious change there was no single command to check every account in the
database, and the checks lived only where a user could open one account at a
time.

Phase 11 asks for data integrity verification and an exit criterion of
recovering from failures while preserving data integrity.

## Decision

1. **``apps.paper_trading.integrity.verify_paper_accounts``** runs
   ``reconcile_paper_account`` over the selected accounts in creation order
   and returns a stable report: ``checked``, ``clean``, ``with_issues``,
   ``ok`` and one entry per account with its issue categories, cash
   difference and counts of order and ledger issues. It accepts an optional
   workspace or account filter (instance or primary key). It does not modify
   any data.
2. **``python manage.py verify_integrity``** exposes the check to operators.
   It prints one line per account with issues, then a summary
   ``Checked N paper account(s): X clean, Y with issues.``, and exits with
   status 1 when any account has issues, so it can gate a restore drill or a
   deployment script. ``--workspace <uuid>`` and ``--account <uuid>`` limit
   the scope; ``--json`` prints the full report for tooling. An unknown or
   malformed id, or an account that is not in the requested workspace, is a
   command error.
3. **The checks are the existing reconciliation rules.** This command adds no
   second definition of a correct account; fixing a reconciliation rule fixes
   both the API and the command. Issues are reported, never repaired
   automatically.

## Consequences

- Operators can verify the whole paper-trading book after a restore, an
  incident or a data migration with one read-only command.
- The command is read-only and safe to run against production while Aegis is
  serving traffic; a clean result is a point-in-time check, not a lock.
- ``documentation/deployment.md`` (Backups section) tells operators to run it
  after a restore.
- Tests cover clean accounts, a tampered cash balance, workspace and account
  filters, JSON output, invalid or mismatched ids and report ordering.
- Audit-log tamper evidence and checks for tables other than paper trading
  are separate follow-ups recorded in ``documentation/threat-model.md``.
