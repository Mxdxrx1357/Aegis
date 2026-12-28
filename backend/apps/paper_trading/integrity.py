"""Cross-account data integrity checks for the simulated OMS.

``reconcile_paper_account`` checks one account. This module runs the same
reconciliation across every stored paper account so an operator can verify the
database after a restore, a crash or a suspicious change without opening each
account in the dashboard.
"""

from .models import PaperAccount
from .services import reconcile_paper_account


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
