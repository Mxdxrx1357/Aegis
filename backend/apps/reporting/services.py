"""Report generation, exports and scheduled email delivery."""

import csv
import io
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from apps.paper_trading.models import PaperFill, PaperStrategyLink
from apps.paper_trading.performance import link_performance
from apps.workspaces.models import Alert, Membership, Workspace
from apps.workspaces.services import record_audit_event

from .models import ScheduledReport

REPORT_SECTIONS = ("performance", "trades", "alerts", "digest")


def _csv_text(rows: list[list[object]]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    for row in rows:
        writer.writerow(row)
    return output.getvalue()


def performance_csv(workspace: Workspace) -> str:
    rows: list[list[object]] = [
        [
            "account",
            "link_id",
            "strategy",
            "version",
            "instrument",
            "timeframe",
            "trades",
            "fees",
            "slippage_cost",
            "total_return",
            "max_drawdown",
            "final_pnl",
        ]
    ]
    links = PaperStrategyLink.objects.filter(
        account__workspace=workspace, account__archived_at__isnull=True
    ).select_related("account", "strategy_version__strategy", "instrument")
    for link in links:
        data = link_performance(link)["paper"]
        rows.append(
            [
                link.account.name,
                str(link.id),
                data["strategy_name"],
                data["version_number"],
                data["instrument_symbol"],
                data["timeframe"],
                data["trade_count"],
                data["fees"],
                data["slippage_cost"],
                data["total_return"],
                data["max_drawdown"],
                data["final_pnl"],
            ]
        )
    return _csv_text(rows)


def trades_csv(workspace: Workspace) -> str:
    rows: list[list[object]] = [
        [
            "account",
            "link_id",
            "order_id",
            "instrument",
            "side",
            "order_type",
            "quantity",
            "price",
            "fee",
            "filled_at",
        ]
    ]
    fills = (
        PaperFill.objects.filter(order__account__workspace=workspace)
        .select_related("order__account", "order__instrument")
        .order_by("filled_at", "id")
    )
    for fill in fills:
        order = fill.order
        rows.append(
            [
                order.account.name,
                str(order.source_link_id) if order.source_link_id else "",
                str(order.id),
                order.instrument.symbol,
                order.side,
                order.order_type,
                format(fill.quantity, "f"),
                format(fill.price, "f"),
                format(fill.fee, "f"),
                fill.filled_at.isoformat(),
            ]
        )
    return _csv_text(rows)


def alerts_csv(workspace: Workspace) -> str:
    rows: list[list[object]] = [
        ["id", "kind", "severity", "summary", "detail", "is_resolved", "created_at", "resolved_at"]
    ]
    for alert in Alert.objects.filter(workspace=workspace).order_by("-created_at")[:500]:
        rows.append(
            [
                str(alert.id),
                alert.kind,
                alert.severity,
                alert.summary,
                alert.detail,
                alert.is_resolved,
                alert.created_at.isoformat(),
                alert.resolved_at.isoformat() if alert.resolved_at else "",
            ]
        )
    return _csv_text(rows)


def digest_csv(workspace: Workspace) -> str:
    """Short summary of workspace health for scheduled emails."""
    from apps.workspaces.models import Alert

    open_alerts = Alert.objects.filter(workspace=workspace, is_resolved=False)
    rows: list[list[object]] = [["metric", "value"]]
    rows.append(["open_alerts", open_alerts.count()])
    rows.append(
        ["open_drift_alerts", open_alerts.filter(kind=Alert.Kind.BACKTEST_DRIFT).count()]
    )
    rows.append(
        ["active_paper_links", PaperStrategyLink.objects.filter(
            account__workspace=workspace, account__archived_at__isnull=True
        ).count()]
    )
    return _csv_text(rows)


def build_report_csv(workspace: Workspace, section: str) -> str:
    if section == "performance":
        return performance_csv(workspace)
    if section == "trades":
        return trades_csv(workspace)
    if section == "alerts":
        return alerts_csv(workspace)
    if section == "digest":
        return digest_csv(workspace)
    raise ValidationError(
        {"section": "Report section must be performance, trades, alerts or digest."}
    )


def next_run_at(*, frequency: str, hour_utc: int, weekday: int, after=None) -> datetime:
    after = (after or timezone.now()).astimezone(dt_timezone.utc)
    candidate = datetime.combine(after.date(), time(hour=int(hour_utc)), tzinfo=dt_timezone.utc)
    if frequency == ScheduledReport.Frequency.WEEKLY:
        days_ahead = (int(weekday) - candidate.weekday()) % 7
        candidate += timedelta(days=days_ahead)
        if candidate <= after:
            candidate += timedelta(days=7)
    else:
        if candidate <= after:
            candidate += timedelta(days=1)
    return candidate


def _clean_recipients(values) -> list[str]:
    if values in (None, ""):
        return []
    if isinstance(values, str):
        values = [item.strip() for item in values.split(",") if item.strip()]
    if not isinstance(values, (list, tuple)):
        raise ValidationError({"recipients": "Recipients must be a list of email addresses."})
    cleaned = []
    for item in values:
        value = str(item).strip().lower()
        if not value or "@" not in value or " " in value:
            raise ValidationError({"recipients": f"Invalid email address: {item!r}."})
        cleaned.append(value)
    return sorted(set(cleaned))


def _clean_sections(values) -> list[str]:
    if values in (None, ""):
        return list(REPORT_SECTIONS)
    if isinstance(values, str):
        values = [item.strip() for item in values.split(",") if item.strip()]
    if not isinstance(values, (list, tuple)):
        raise ValidationError({"sections": "Sections must be a list."})
    cleaned = []
    for value in values:
        item = str(value).strip().lower()
        if item not in REPORT_SECTIONS:
            raise ValidationError({"sections": f"Unknown report section: {item}."})
        if item not in cleaned:
            cleaned.append(item)
    if not cleaned:
        raise ValidationError({"sections": "Choose at least one report section."})
    return cleaned


def create_scheduled_report(
    *,
    workspace: Workspace,
    name: str,
    frequency: str = ScheduledReport.Frequency.DAILY,
    hour_utc: int = 8,
    weekday: int = 0,
    recipients=None,
    sections=None,
    is_active: bool = True,
    actor=None,
) -> ScheduledReport:
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Report name cannot be empty."})
    if frequency not in ScheduledReport.Frequency.values:
        raise ValidationError({"frequency": "Frequency must be daily or weekly."})
    if not 0 <= int(hour_utc) <= 23:
        raise ValidationError({"hour_utc": "Hour must be between 0 and 23 UTC."})
    if not 0 <= int(weekday) <= 6:
        raise ValidationError({"weekday": "Weekday must be between 0 and 6."})
    if ScheduledReport.objects.filter(workspace=workspace, name=name).exists():
        raise ValidationError({"name": "A scheduled report with this name already exists."})
    report = ScheduledReport.objects.create(
        workspace=workspace,
        name=name,
        frequency=frequency,
        hour_utc=int(hour_utc),
        weekday=int(weekday),
        recipients=_clean_recipients(recipients),
        sections=_clean_sections(sections),
        is_active=bool(is_active),
        created_by=actor,
        next_run_at=next_run_at(
            frequency=frequency, hour_utc=int(hour_utc), weekday=int(weekday)
        ),
    )
    record_audit_event(
        workspace=workspace,
        action="report.schedule_created",
        actor=actor,
        target_type="scheduled_report",
        target_id=str(report.id),
        metadata={"name": report.name, "frequency": report.frequency},
    )
    return report


def update_scheduled_report(*, report: ScheduledReport, changes: dict, actor=None) -> ScheduledReport:
    data = {}
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if not name:
            raise ValidationError({"name": "Report name cannot be empty."})
        if ScheduledReport.objects.filter(workspace=report.workspace, name=name).exclude(pk=report.pk).exists():
            raise ValidationError({"name": "A scheduled report with this name already exists."})
        data["name"] = name
    if "frequency" in changes:
        if changes["frequency"] not in ScheduledReport.Frequency.values:
            raise ValidationError({"frequency": "Frequency must be daily or weekly."})
        data["frequency"] = changes["frequency"]
    if "hour_utc" in changes:
        hour = int(changes["hour_utc"])
        if not 0 <= hour <= 23:
            raise ValidationError({"hour_utc": "Hour must be between 0 and 23 UTC."})
        data["hour_utc"] = hour
    if "weekday" in changes:
        weekday = int(changes["weekday"])
        if not 0 <= weekday <= 6:
            raise ValidationError({"weekday": "Weekday must be between 0 and 6."})
        data["weekday"] = weekday
    if "recipients" in changes:
        data["recipients"] = _clean_recipients(changes["recipients"])
    if "sections" in changes:
        data["sections"] = _clean_sections(changes["sections"])
    if "is_active" in changes:
        data["is_active"] = bool(changes["is_active"])
    if not data:
        raise ValidationError({"detail": "Provide at least one field to update."})
    with transaction.atomic():
        locked = ScheduledReport.objects.select_for_update().get(pk=report.pk)
        for field, value in data.items():
            setattr(locked, field, value)
        locked.next_run_at = next_run_at(
            frequency=locked.frequency, hour_utc=locked.hour_utc, weekday=locked.weekday
        )
        locked.save(update_fields=[*data, "next_run_at", "updated_at"])
    record_audit_event(
        workspace=report.workspace,
        action="report.schedule_updated",
        actor=actor,
        target_type="scheduled_report",
        target_id=str(locked.id),
    )
    return locked


def delete_scheduled_report(*, report: ScheduledReport, actor=None) -> None:
    workspace = report.workspace
    report_id = str(report.id)
    report.delete()
    record_audit_event(
        workspace=workspace,
        action="report.schedule_deleted",
        actor=actor,
        target_type="scheduled_report",
        target_id=report_id,
    )


def _report_recipients(report: ScheduledReport) -> list[str]:
    if report.recipients:
        return list(report.recipients)
    return list(
        Membership.objects.filter(
            workspace=report.workspace,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN],
            user__is_active=True,
        )
        .values_list("user__email", flat=True)
        .distinct()
        .order_by("user__email")
    )


def send_scheduled_report(report: ScheduledReport, *, now=None) -> bool:
    now = now or timezone.now()
    recipients = _report_recipients(report)
    if not recipients:
        return False
    sections = report.sections or list(REPORT_SECTIONS)
    message = EmailMessage(
        subject=f"[Aegis] {report.name} report",
        body=(
            f"Workspace: {report.workspace.name}\n"
            f"Report: {report.name}\n"
            f"Frequency: {report.frequency}\n"
            "See the attached CSV files."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )
    for section in sections:
        message.attach(
            f"{section}.csv",
            build_report_csv(report.workspace, section),
            "text/csv",
        )
    message.send(fail_silently=False)
    report.last_sent_at = now
    report.next_run_at = next_run_at(
        frequency=report.frequency,
        hour_utc=report.hour_utc,
        weekday=report.weekday,
        after=now,
    )
    report.save(update_fields=["last_sent_at", "next_run_at", "updated_at"])
    record_audit_event(
        workspace=report.workspace,
        action="report.sent",
        actor=None,
        target_type="scheduled_report",
        target_id=str(report.id),
        metadata={"recipients": len(recipients), "sections": sections},
    )
    return True


def send_due_reports(*, now=None) -> int:
    now = now or timezone.now()
    due = list(
        ScheduledReport.objects.filter(
            is_active=True, next_run_at__isnull=False, next_run_at__lte=now
        ).select_related("workspace")
    )
    sent = 0
    for report in due:
        try:
            if send_scheduled_report(report, now=now):
                sent += 1
        except Exception:  # noqa: BLE001 - one report must not stop other reports.
            import logging

            logging.getLogger(__name__).exception(
                "Scheduled report %s failed to send", report.pk
            )
    return sent


def export_filename(workspace: Workspace, section: str) -> str:
    return f"aegis-{workspace.slug}-{section}.csv"
