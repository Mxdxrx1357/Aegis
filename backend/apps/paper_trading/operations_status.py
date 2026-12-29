"""Read-only autonomous paper-operation status for operators.

``paper_operations_status`` summarises automatic paper trading in one
workspace: accounts and their pause reasons, strategy links and their lag or
errors, open orders, open alerts, the scheduled paper jobs and the
reconciliation guard. It never writes, never raises alerts and never runs a
reconciliation itself; the scheduled tasks own those side effects.

``status`` is ``ok`` when no issue is open, ``degraded`` when only warning
issues are open and ``halted`` when at least one critical issue is open.
Intentional pauses (the workspace kill switch, a manual account pause) are
warnings; failed or protective automatic halts (auto-paused accounts,
dead-lettered or overdue paper jobs, open critical alerts) are critical.
"""

from django.utils import timezone

from apps.workspaces.jobs import (
    DEAD_LETTER,
    SUCCEEDED,
    overdue_scheduled_jobs,
    scheduled_job_health,
)
from apps.workspaces.models import Alert, ScheduledJobRun

from . import services as paper_services
from .integrity import RECONCILIATION_PAUSE_PREFIX
from .models import (
    PaperAccount,
    PaperOrder,
    PaperStrategyLink,
    PaperTradingControl,
)

OPEN_ORDER_STATUSES = (
    PaperOrder.Status.PENDING,
    PaperOrder.Status.PARTIALLY_FILLED,
)
PAPER_JOBS = (
    "apps.paper_trading.tasks.catch_up_paper_strategy_links",
    "apps.paper_trading.tasks.process_paper_pending_orders",
    "apps.paper_trading.tasks.evaluate_paper_safety_pauses",
    "apps.paper_trading.tasks.reconcile_paper_accounts",
    "apps.paper_trading.tasks.evaluate_paper_link_lag",
    "apps.paper_trading.tasks.evaluate_paper_drift",
    "apps.paper_trading.tasks.evaluate_paper_risk_alerts",
    "apps.paper_trading.tasks.evaluate_paper_execution_anomalies",
    "apps.paper_trading.tasks.record_paper_equity_snapshots",
)
RECONCILIATION_JOB = "apps.paper_trading.tasks.reconcile_paper_accounts"
MAX_OPEN_ALERTS = 50


def _iso(value):
    return value.isoformat() if value is not None else None


def _account_pause(account) -> tuple[str, str]:
    """Return ``(kind, reason)`` for an account pause.

    ``kind`` is ``manual`` (operator kill switch), ``reconciliation``
    (scheduled reconciliation mismatch pause), ``auto`` (any other automatic
    safety pause) or an empty string when the account is not paused.
    """
    if account.trading_paused:
        return "manual", account.auto_pause_reason or "Manual trading pause."
    if account.auto_paused:
        reason = account.auto_pause_reason or "Automatic safety pause."
        if reason.startswith(RECONCILIATION_PAUSE_PREFIX):
            return "reconciliation", reason
        return "auto", reason
    return "", ""


def _link_claim_stale(link, now) -> bool:
    """True when an active link holds a processing claim older than allowed."""
    if not link.is_active or link.processing_candle_at is None:
        return False
    if link.processing_started_at is None:
        return False
    return link.processing_started_at < now - paper_services.PROCESSING_STALE_AFTER


def paper_operations_status(workspace, now=None) -> dict:
    """Return a read-only health summary of autonomous paper operation."""
    now = now or timezone.now()
    workspace_id = getattr(workspace, "pk", workspace)
    issues: list[dict] = []

    def add_issue(code: str, severity: str, message: str, **extra) -> None:
        issues.append(
            {"code": code, "severity": severity, "message": message, **extra}
        )

    control = PaperTradingControl.objects.filter(workspace_id=workspace_id).first()
    auto_trading_paused = bool(control and control.auto_trading_paused)
    if auto_trading_paused:
        add_issue(
            "workspace_auto_trading_paused",
            "warning",
            "Workspace automatic paper trading is paused by the kill switch.",
        )

    accounts = list(
        PaperAccount.objects.filter(workspace_id=workspace_id).order_by(
            "created_at", "id"
        )
    )
    account_rows = []
    active_accounts = []
    reconciliation_paused = []
    counts = {
        "paused": 0,
        "auto_paused": 0,
        "manually_paused": 0,
    }
    for account in accounts:
        active = bool(account.is_active and account.archived_at is None)
        kind, reason = _account_pause(account)
        if active:
            active_accounts.append(account)
            if kind:
                counts["paused"] += 1
            if account.auto_paused:
                counts["auto_paused"] += 1
            if account.trading_paused:
                counts["manually_paused"] += 1
            if kind == "reconciliation":
                reconciliation_paused.append(
                    {
                        "account_id": str(account.id),
                        "name": account.name,
                        "reason": reason,
                    }
                )
                add_issue(
                    "account_reconciliation_paused",
                    "critical",
                    f"Account {account.name} is paused by a reconciliation mismatch: {reason}",
                    account_id=str(account.id),
                )
            elif kind == "auto":
                add_issue(
                    "account_auto_paused",
                    "critical",
                    f"Account {account.name} is paused by a safety rule: {reason}",
                    account_id=str(account.id),
                )
            elif kind == "manual":
                add_issue(
                    "account_manually_paused",
                    "warning",
                    f"Account {account.name} is manually paused: {reason}",
                    account_id=str(account.id),
                )
        account_rows.append(
            {
                "id": str(account.id),
                "name": account.name,
                "is_active": bool(account.is_active),
                "archived": account.archived_at is not None,
                "cash": str(account.cash),
                "paused": bool(kind),
                "pause_kind": kind or None,
                "pause_reason": reason,
                "paused_at": _iso(account.paused_at or account.auto_paused_at),
                "trading_paused": bool(account.trading_paused),
                "auto_paused": bool(account.auto_paused),
            }
        )

    links = list(
        PaperStrategyLink.objects.filter(account__workspace_id=workspace_id)
        .select_related("account", "instrument")
        .order_by("account__name", "created_at", "id")
    )
    link_rows = []
    link_counts = {"active": 0, "auto_paused": 0, "with_errors": 0, "lagging": 0}
    for link in links:
        stale_claim = _link_claim_stale(link, now)
        # Worker-lag pauses record their reason in last_error rather than
        # auto_pause_reason, so fall back to it for the reported reason.
        pause_reason = link.auto_pause_reason or (
            link.last_error if link.auto_paused else ""
        )
        if link.is_active:
            link_counts["active"] += 1
            if link.auto_paused:
                link_counts["auto_paused"] += 1
                add_issue(
                    "link_auto_paused",
                    "warning",
                    f"Link {link.instrument.symbol} {link.timeframe} on account "
                    f"{link.account.name} is auto-paused: "
                    f"{pause_reason or 'no reason recorded.'}",
                    link_id=str(link.id),
                )
            else:
                if link.last_error:
                    link_counts["with_errors"] += 1
                    add_issue(
                        "link_error",
                        "warning",
                        f"Link {link.instrument.symbol} {link.timeframe} on account "
                        f"{link.account.name} reports: {link.last_error}",
                        link_id=str(link.id),
                    )
                if link.lag_count:
                    link_counts["lagging"] += 1
                    add_issue(
                        "link_lagging",
                        "warning",
                        f"Link {link.instrument.symbol} {link.timeframe} on account "
                        f"{link.account.name} is behind by {link.lag_count} "
                        "consecutive lag checks.",
                        link_id=str(link.id),
                    )
            if stale_claim:
                add_issue(
                    "link_processing_stale",
                    "warning",
                    f"Link {link.instrument.symbol} {link.timeframe} on account "
                    f"{link.account.name} holds an unfinished candle claim from "
                    f"{_iso(link.processing_started_at)}.",
                    link_id=str(link.id),
                )
        link_rows.append(
            {
                "id": str(link.id),
                "account_id": str(link.account_id),
                "account_name": link.account.name,
                "instrument": link.instrument.symbol,
                "timeframe": link.timeframe,
                "is_active": bool(link.is_active),
                "auto_paused": bool(link.auto_paused),
                "auto_pause_reason": pause_reason,
                "lag_count": link.lag_count,
                "last_candle_at": _iso(link.last_candle_at),
                "processing_candle_at": _iso(link.processing_candle_at),
                "processing_started_at": _iso(link.processing_started_at),
                "stale_claim": stale_claim,
                "last_error": link.last_error,
            }
        )

    health = {
        item["name"]: item
        for item in scheduled_job_health(now=now, history=1)
    }
    overdue = overdue_scheduled_jobs(now=now)
    job_rows = []
    dead_letter_jobs = []
    overdue_jobs = []
    stale_jobs = []
    for name in PAPER_JOBS:
        item = health.get(name)
        if item is None:
            continue
        is_overdue = name in overdue
        is_stale = bool(item.get("stale"))
        if item["status"] == DEAD_LETTER:
            dead_letter_jobs.append(name)
        if is_overdue:
            overdue_jobs.append(name)
        if is_stale:
            stale_jobs.append(name)
        job_rows.append(
            {
                "name": name,
                "status": item["status"],
                "started_at": item["started_at"],
                "finished_at": item["finished_at"],
                "error": item["error"],
                "overdue": is_overdue,
                "stale": is_stale,
                "overdue_for_seconds": (
                    overdue[name]["age_seconds"] if is_overdue else None
                ),
                "threshold_seconds": (
                    overdue[name]["threshold_seconds"] if is_overdue else None
                ),
            }
        )
    for name in dead_letter_jobs:
        add_issue(
            "job_dead_letter",
            "critical",
            f"Paper job {name} is dead-lettered; acknowledge it to let it run again.",
            job=name,
        )
    for name in overdue_jobs:
        add_issue(
            "job_overdue",
            "critical",
            f"Paper job {name} has not reported activity for "
            f"{overdue[name]['age_seconds']}s (threshold "
            f"{overdue[name]['threshold_seconds']:g}s).",
            job=name,
        )
    for name in stale_jobs:
        add_issue(
            "job_stale",
            "warning",
            f"Paper job {name} holds an expired lease and is waiting for maintenance.",
            job=name,
        )

    latest_reconcile = health.get(RECONCILIATION_JOB)
    last_success = (
        ScheduledJobRun.objects.filter(
            name=RECONCILIATION_JOB, status=SUCCEEDED
        )
        .order_by("-finished_at", "-started_at")
        .values_list("finished_at", flat=True)
        .first()
    )

    open_alerts = list(
        Alert.objects.filter(workspace_id=workspace_id, is_resolved=False).order_by(
            "-created_at", "-id"
        )
    )
    alert_counts = {"critical": 0, "warning": 0, "info": 0}
    for alert in open_alerts:
        severity = alert.severity
        alert_counts[severity] = alert_counts.get(severity, 0) + 1
    if alert_counts["critical"]:
        add_issue(
            "open_critical_alerts",
            "critical",
            f"{alert_counts['critical']} open critical alert(s) need attention.",
        )
    if alert_counts["warning"]:
        add_issue(
            "open_warning_alerts",
            "warning",
            f"{alert_counts['warning']} open warning alert(s).",
        )

    issues.sort(key=lambda item: 0 if item["severity"] == "critical" else 1)
    severities = {item["severity"] for item in issues}
    if "critical" in severities:
        status_value = "halted"
    elif "warning" in severities:
        status_value = "degraded"
    else:
        status_value = "ok"

    return {
        "generated_at": now.isoformat(),
        "workspace_id": str(workspace_id),
        "status": status_value,
        "auto_trading_paused": auto_trading_paused,
        "issues": issues,
        "summary": {
            "accounts": {
                "total": len(accounts),
                "active": len(active_accounts),
                "paused": counts["paused"],
                "auto_paused": counts["auto_paused"],
                "manually_paused": counts["manually_paused"],
                "reconciliation_paused": len(reconciliation_paused),
            },
            "links": {
                "total": len(links),
                **link_counts,
            },
            "open_orders": PaperOrder.objects.filter(
                account__workspace_id=workspace_id,
                status__in=OPEN_ORDER_STATUSES,
            ).count(),
            "alerts": {
                "open": len(open_alerts),
                "critical": alert_counts["critical"],
                "warning": alert_counts["warning"],
                "info": alert_counts["info"],
            },
            "jobs": {
                "tracked": len(job_rows),
                "overdue": len(overdue_jobs),
                "dead_letter": len(dead_letter_jobs),
                "stale": len(stale_jobs),
            },
        },
        "accounts": account_rows,
        "links": link_rows,
        "alerts": [
            {
                "id": str(alert.id),
                "kind": alert.kind,
                "severity": alert.severity,
                "summary": alert.summary,
                "source_type": alert.source_type,
                "source_id": alert.source_id,
                "created_at": _iso(alert.created_at),
            }
            for alert in open_alerts[:MAX_OPEN_ALERTS]
        ],
        "jobs": {
            "tracked": job_rows,
            "overdue": overdue_jobs,
            "dead_letter": dead_letter_jobs,
            "stale": stale_jobs,
        },
        "reconciliation": {
            "job": (
                {
                    "name": latest_reconcile["name"],
                    "status": latest_reconcile["status"],
                    "started_at": latest_reconcile["started_at"],
                    "finished_at": latest_reconcile["finished_at"],
                    "error": latest_reconcile["error"],
                    "overdue": RECONCILIATION_JOB in overdue_jobs,
                }
                if latest_reconcile is not None
                else None
            ),
            "last_success_at": _iso(last_success),
            "paused_accounts": reconciliation_paused,
        },
    }