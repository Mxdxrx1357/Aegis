"""Cross-account data integrity checks for the simulated OMS.

``reconcile_paper_account`` checks one account. This module runs the same
reconciliation across every stored paper account so an operator can verify the
database after a restore, a crash or a suspicious change without opening each
account in the dashboard.
"""

from .models import PaperAccount
from .services import reconcile_paper_account

# Reason prefix for accounts auto-paused by the scheduled reconciliation guard.
# Only this prefix is cleared automatically by the guard itself.
RECONCILIATION_PAUSE_PREFIX = "Paused by reconciliation mismatch: "


def verify_paper_accounts(*, workspace=None, account=None) -> dict:
    """Reconcile the selected paper accounts and summarise their issues.

    ``workspace`` limits the check to one workspace and ``account`` to one
    paper account; each may be a model instance or a primary key. Accounts are
    visited in creation order so the report and command output are repeatable.
    The returned dictionary always has the same shape:

    - ``checked``, ``clean`` and ``with_issues``: counts.
    - ``ok``: true only when every checked account reconciled cleanly.
    - ``accounts``: one entry per account with its issue codes, the cash
      difference and the number of order and ledger issues.
    """
    queryset = PaperAccount.objects.select_related("workspace").order_by(
        "created_at", "id"
    )
    if account is not None:
        queryset = queryset.filter(pk=getattr(account, "pk", account))
    if workspace is not None:
        queryset = queryset.filter(workspace_id=getattr(workspace, "pk", workspace))

    report = {
        "checked": 0,
        "clean": 0,
        "with_issues": 0,
        "ok": True,
        "accounts": [],
    }
    for item in queryset.iterator():
        result = reconcile_paper_account(item)
        clean = bool(result["ok"])
        report["checked"] += 1
        if clean:
            report["clean"] += 1
        else:
            report["with_issues"] += 1
            report["ok"] = False
        report["accounts"].append(
            {
                "account_id": str(item.id),
                "name": item.name,
                "workspace_id": str(item.workspace_id),
                "ok": clean,
                "issues": list(result["issues"]),
                "cash_difference": str(result["cash_difference"]),
                "order_issues": len(result["order_issues"]),
                "ledger_issues": len(result["ledger_issues"]),
            }
        )
    return report


def _reconciliation_issue_codes(account) -> tuple[dict, dict, list[str]]:
    """Return the stored-table report, journal report and sorted issue codes.

    The stored-table reconciliation always counts. The journal comparison
    counts too once the account has any journal history; an account with no
    journal events at all predates the journal and is checked only against
    its own orders, fills and ledger.
    """
    from apps.journal.replay import compare_journal_to_database

    stored = reconcile_paper_account(account)
    journal = compare_journal_to_database(account=account)
    codes = set(stored["issues"])
    journal_codes = {issue["code"] for issue in journal["issues"]}
    if "account_not_journaled" not in journal_codes:
        codes.update(journal_codes)
    return stored, journal, sorted(codes)


def evaluate_paper_reconciliation(*, workspace=None, now=None) -> dict:
    """Reconcile active paper accounts and auto-pause or auto-resume them.

    Each active account is checked with `reconcile_paper_account` (stored
    cash against orders, fills and the cash ledger) and, when it has journal
    history, with `compare_journal_to_database`. An account with a mismatch
    that is not already paused is auto-paused with a
    `Paused by reconciliation mismatch: ...` reason, audited and alerted
    through the regular safety-pause path. An account auto-paused with that
    reason resumes once it reconciles cleanly again. Manual kill switches and
    other auto-pause reasons are never replaced or cleared here.

    Returns a report with counts (`checked`, `clean`, `with_issues`,
    `paused`, `resumed`, `ok`) and one entry per checked account with its
    issue codes and the action taken.
    """
    from django.utils import timezone

    from .services import (
        _change_account_auto_pause_reason,
        _mark_account_auto_paused,
        _resume_account_auto_pause,
        evaluate_paper_safety_pauses,
    )

    now = now or timezone.now()
    queryset = (
        PaperAccount.objects.filter(is_active=True)
        .select_related("workspace")
        .order_by("created_at", "id")
    )
    if workspace is not None:
        queryset = queryset.filter(workspace_id=getattr(workspace, "pk", workspace))

    report = {
        "checked": 0,
        "clean": 0,
        "with_issues": 0,
        "paused": 0,
        "resumed": 0,
        "ok": True,
        "accounts": [],
    }
    for account in queryset:
        _stored, _journal, codes = _reconciliation_issue_codes(account)
        report["checked"] += 1
        reason = (
            (RECONCILIATION_PAUSE_PREFIX + ", ".join(codes))[:200] if codes else ""
        )
        action = "clean"
        if codes:
            report["with_issues"] += 1
            report["ok"] = False
            if account.trading_paused:
                action = "manual_pause"
            elif account.auto_paused:
                if account.auto_pause_reason.startswith(RECONCILIATION_PAUSE_PREFIX):
                    if account.auto_pause_reason != reason:
                        _change_account_auto_pause_reason(
                            account, account.auto_pause_reason, reason, now
                        )
                    action = "halted"
                else:
                    action = "already_paused"
            else:
                _mark_account_auto_paused(account, reason, now)
                report["paused"] += 1
                action = "paused"
        else:
            report["clean"] += 1
            if account.trading_paused:
                action = "manual_pause"
            elif account.auto_paused and account.auto_pause_reason.startswith(
                RECONCILIATION_PAUSE_PREFIX
            ):
                if _resume_account_auto_pause(account, account.auto_pause_reason):
                    report["resumed"] += 1
                    # A daily-loss or drawdown breach still applies after the
                    # data is repaired; re-evaluate so it holds the pause.
                    evaluate_paper_safety_pauses(workspace=account.workspace, now=now)
                    action = "resumed"
                else:
                    action = "already_paused"
        report["accounts"].append(
            {
                "account_id": str(account.id),
                "name": account.name,
                "workspace_id": str(account.workspace_id),
                "ok": not codes,
                "issues": codes,
                "action": action,
            }
        )
    return report
