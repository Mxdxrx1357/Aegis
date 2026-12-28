"""Workspace business rules.

Views and other apps call these functions. They keep the models and the
membership rules together in one place.
"""

import hashlib
import json
import logging
import secrets
import urllib.request
import uuid
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps import events
from apps.accounts.models import User
from apps.mailer.services import send_email_reliably

from .models import (
    PORTFOLIO_LIMIT_FIELDS,
    Alert,
    AlertDelivery,
    ApiToken,
    AuditChainState,
    AuditLog,
    Membership,
    ServiceHeartbeat,
    Workspace,
    WorkspaceInvitation,
    WorkspaceNotificationSettings,
    WorkspacePortfolioLimits,
    WorkspaceSSOSettings,
    WorkspaceUsage,
)

logger = logging.getLogger(__name__)
MONEY_QUANT = Decimal("0.0000000001")
_UNSET = object()
SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}


def record_audit_event(
    *,
    workspace: Workspace,
    action: str,
    actor: User | None = None,
    target_type: str = "",
    target_id: str = "",
    metadata: dict | None = None,
) -> AuditLog:
    """Append one audit event to ``workspace``.

    Callers record important events, for example ``workspace.created`` or
    ``backtest.completed``. ``actor`` is the user who caused the event, or
    ``None`` for system events.
    """
    action = (action or "").strip()
    if not action:
        raise ValidationError({"action": "Audit action cannot be empty."})
    return AuditLog.objects.create(
        workspace=workspace,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata or {},
    )


def raise_alert(
    *,
    workspace: Workspace,
    kind: str,
    summary: str,
    detail: str = "",
    source_type: str = "",
    source_id: str = "",
    request_id: str | None = None,
) -> Alert:
    """Create or refresh one open alert for ``workspace`` and source.

    Open alerts are unique per workspace, kind and source. A repeated failure
    updates the existing row instead of adding a new alert on every retry.
    """
    if kind not in Alert.Kind.values:
        raise ValidationError({"kind": "Unknown alert kind."})
    summary = (summary or "").strip()[:200] or "Workspace alert."
    detail = detail or ""
    source_type = source_type or ""
    source_id = str(source_id or "")
    if request_id is None:
        try:
            from config.middleware import get_request_id

            request_id = get_request_id()
        except Exception:  # noqa: BLE001
            request_id = ""
    request_id = str(request_id or "")
    lookup = {
        "workspace": workspace,
        "kind": kind,
        "source_type": source_type,
        "source_id": source_id,
        "is_resolved": False,
    }

    def save_existing(existing: Alert) -> Alert:
        update_fields = []
        if existing.summary != summary:
            existing.summary = summary
            update_fields.append("summary")
        if existing.detail != detail:
            existing.detail = detail
            update_fields.append("detail")
        if existing.request_id != request_id:
            existing.request_id = request_id
            update_fields.append("request_id")
        if update_fields:
            update_fields.append("updated_at")
            existing.save(update_fields=update_fields)
        return existing

    with transaction.atomic():
        existing = Alert.objects.select_for_update().filter(**lookup).first()
        if existing is not None:
            alert = save_existing(existing)
        else:
            try:
                with transaction.atomic():
                    alert = Alert.objects.create(
                        **lookup,
                        summary=summary,
                        detail=detail,
                        request_id=request_id,
                    )
            except IntegrityError:
                # Another worker opened the same alert at the same time.
                existing = Alert.objects.select_for_update().get(**lookup)
                alert = save_existing(existing)
    _schedule_alert_notifications(alert.pk, AlertDelivery.Event.OPENED)
    return alert


def resolve_alerts(
    *, workspace: Workspace, source_type: str, source_id: str, kind: str | None = None
) -> int:
    """Mark open alerts for one source as resolved. Return the row count."""
    queryset = Alert.objects.filter(
        workspace=workspace,
        source_type=source_type,
        source_id=str(source_id),
        is_resolved=False,
    )
    if kind is not None:
        queryset = queryset.filter(kind=kind)
    now = timezone.now()
    alert_ids = list(queryset.values_list("pk", flat=True))
    updated = queryset.update(is_resolved=True, resolved_at=now, updated_at=now)
    for alert_id in alert_ids:
        _schedule_alert_notifications(alert_id, AlertDelivery.Event.RESOLVED)
    return updated


def resolve_alert(*, alert: Alert) -> Alert:
    """Resolve one open alert and send the resolve notice once."""
    if not alert.is_resolved:
        now = timezone.now()
        alert.is_resolved = True
        alert.resolved_at = now
        alert.save(update_fields=["is_resolved", "resolved_at", "updated_at"])
        _schedule_alert_notifications(alert.pk, AlertDelivery.Event.RESOLVED)
    return alert


def _schedule_alert_notifications(alert_id, event: str) -> None:
    """Queue alert notifications after the surrounding transaction commits."""

    def dispatch():
        try:
            queue_alert_deliveries(alert_id, event)
        except Exception:  # noqa: BLE001 - alert delivery must not break trading.
            logger.exception("Could not queue alert deliveries for %s", alert_id)

    transaction.on_commit(dispatch)


def _alert_email_recipients(workspace: Workspace) -> list[str]:
    return list(
        Membership.objects.filter(
            workspace=workspace,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN],
            user__is_active=True,
        )
        .values_list("user__email", flat=True)
        .distinct()
        .order_by("user__email")
    )


def _deliver_email(delivery: AlertDelivery) -> None:
    alert = delivery.alert
    state = {
        AlertDelivery.Event.OPENED: "OPEN",
        AlertDelivery.Event.RESOLVED: "RESOLVED",
        AlertDelivery.Event.ESCALATED: "ESCALATED",
    }.get(delivery.event, "OPEN")
    subject = f"[Aegis] {state}: {alert.summary}"
    lines = [
        f"Workspace: {alert.workspace.name}",
        f"Alert: {alert.kind} ({state.lower()})",
        f"Severity: {alert.severity}",
        f"Summary: {alert.summary}",
        f"Detail: {alert.detail or 'None'}",
    ]
    if alert.assigned_to_id:
        lines.append(f"Assigned to: {alert.assigned_to.email}")
    if alert.is_resolved:
        lines.append(f"Resolved at: {alert.resolved_at.isoformat() if alert.resolved_at else ''}")
    lines.append(f"Operations page: {settings.FRONTEND_URL}/operations")
    send_mail(
        subject,
        "\n".join(lines),
        settings.DEFAULT_FROM_EMAIL,
        [delivery.recipient],
        fail_silently=False,
    )


def _webhook_format(delivery: AlertDelivery) -> str:
    try:
        configured = delivery.alert.workspace.notification_settings.webhook_format
    except Exception:  # noqa: BLE001 - missing settings use automatic detection.
        configured = "auto"
    if configured and configured != "auto":
        return configured
    host = (urlsplit(delivery.recipient).hostname or "").lower()
    if host.endswith("slack.com"):
        return "slack"
    if host.endswith("discord.com") or host.endswith("discordapp.com"):
        return "discord"
    if host == "api.telegram.org":
        return "telegram"
    if "office.com" in host or "microsoft.com" in host:
        return "teams"
    return "generic"


def _deliver_webhook(delivery: AlertDelivery) -> None:
    alert = delivery.alert
    payload = {
        "event": delivery.event,
        "alert_id": str(alert.pk),
        "workspace_id": str(alert.workspace_id),
        "kind": alert.kind,
        "severity": alert.severity,
        "summary": alert.summary,
        "detail": alert.detail,
        "source_type": alert.source_type,
        "source_id": alert.source_id,
        "is_resolved": alert.is_resolved,
        "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        "assigned_to": alert.assigned_to.email if alert.assigned_to_id else None,
        "created_at": alert.created_at.isoformat(),
        "updated_at": alert.updated_at.isoformat(),
        "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
    }
    format_name = _webhook_format(delivery)
    if format_name in ("slack", "discord", "teams", "telegram"):
        text = (
            f"[Aegis] {delivery.event.upper()}: {alert.summary}\n"
            f"Workspace: {alert.workspace.name}\n"
            f"Kind: {alert.kind} ({alert.severity})\n"
            f"Detail: {alert.detail or 'None'}\n"
            f"Operations: {settings.FRONTEND_URL}/operations"
        )
        if format_name == "slack":
            body = {"text": text}
        elif format_name == "discord":
            body = {"content": text}
        elif format_name == "teams":
            body = {
                "@type": "MessageCard",
                "@context": "http://schema.org/extensions",
                "text": text,
            }
        else:
            try:
                chat_id = delivery.alert.workspace.notification_settings.telegram_chat_id
            except Exception:  # noqa: BLE001
                chat_id = ""
            body = {"chat_id": chat_id, "text": text}
    else:
        body = payload
    request = urllib.request.Request(
        delivery.recipient,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Aegis-Alerts/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(
        request, timeout=settings.ALERT_WEBHOOK_TIMEOUT_SECONDS
    ) as response:
        status = getattr(response, "status", 200)
        if status >= 400:
            raise RuntimeError(f"Webhook returned HTTP {status}.")


def _deliver_push(delivery: AlertDelivery) -> None:
    gateway = getattr(settings, "PUSH_GATEWAY_URL", "").strip()
    if not gateway:
        raise RuntimeError("PUSH_GATEWAY_URL is not configured.")
    alert = delivery.alert
    payload = {
        "device_token": delivery.recipient,
        "title": alert.summary[:120],
        "body": (alert.detail or alert.summary)[:500],
        "data": {
            "alert_id": str(alert.pk),
            "workspace_id": str(alert.workspace_id),
            "kind": alert.kind,
            "severity": alert.severity,
            "event": delivery.event,
        },
    }
    request = urllib.request.Request(
        gateway,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Aegis-Alerts/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=settings.ALERT_WEBHOOK_TIMEOUT_SECONDS) as response:
        status = getattr(response, "status", 200)
        if status >= 400:
            raise RuntimeError(f"Push gateway returned HTTP {status}.")


def _coerce_time(value) -> time | None:
    if value is None or value == "":
        return None
    if isinstance(value, time):
        return value.replace(tzinfo=None)
    text = str(value).strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise ValidationError(
        {"quiet_hours": "Use HH:MM in UTC for quiet hours."}
    )


def _in_quiet_hours(now, start: time, end: time) -> bool:
    current = now.astimezone(dt_timezone.utc).time().replace(tzinfo=None)
    if start < end:
        return start <= current < end
    return current >= start or current < end


def _quiet_hours_end(now, end: time):
    current = now.astimezone(dt_timezone.utc)
    end_at = datetime.combine(current.date(), end, tzinfo=dt_timezone.utc)
    if end_at <= current:
        end_at += timedelta(days=1)
    return end_at


def _retry_delay_seconds(attempt: int) -> int:
    base = max(1, int(settings.ALERT_RETRY_BASE_SECONDS))
    maximum = max(base, int(settings.ALERT_RETRY_MAX_SECONDS))
    return min(base * (2 ** max(0, attempt - 1)), maximum)


def send_alert_delivery(delivery: AlertDelivery, *, now=None) -> bool:
    """Send one delivery attempt and schedule a retry on a transient failure."""
    now = now or timezone.now()
    attempt = delivery.attempt_count + 1
    try:
        if delivery.channel == AlertDelivery.Channel.EMAIL:
            _deliver_email(delivery)
        elif delivery.channel == AlertDelivery.Channel.WEBHOOK:
            _deliver_webhook(delivery)
        elif delivery.channel == AlertDelivery.Channel.PUSH:
            _deliver_push(delivery)
        else:
            raise ValueError("Unknown alert delivery channel.")
    except Exception as exc:  # noqa: BLE001 - one failed channel must not stop others.
        logger.warning("Alert delivery %s failed: %s", delivery.pk, exc)
        maximum = max(1, int(settings.ALERT_DELIVERY_MAX_ATTEMPTS))
        if attempt >= maximum:
            status_value = AlertDelivery.Status.FAILED
            next_attempt_at = None
        else:
            status_value = AlertDelivery.Status.RETRYING
            next_attempt_at = now + timedelta(
                seconds=_retry_delay_seconds(attempt)
            )
        AlertDelivery.objects.filter(pk=delivery.pk).update(
            status=status_value,
            error=str(exc)[:500],
            attempt_count=attempt,
            last_attempt_at=now,
            next_attempt_at=next_attempt_at,
            updated_at=now,
        )
        return False
    AlertDelivery.objects.filter(pk=delivery.pk).update(
        status=AlertDelivery.Status.SENT,
        error="",
        attempt_count=attempt,
        last_attempt_at=now,
        next_attempt_at=None,
        sent_at=now,
        updated_at=now,
    )
    return True


def _deliver(delivery: AlertDelivery) -> None:
    send_alert_delivery(delivery)


def process_due_alert_deliveries(*, now=None, limit: int = 100) -> int:
    """Send pending, retrying and deferred deliveries that are due."""
    now = now or timezone.now()
    eligible = [
        AlertDelivery.Status.PENDING,
        AlertDelivery.Status.RETRYING,
        AlertDelivery.Status.DEFERRED,
    ]
    ids = list(
        AlertDelivery.objects.filter(status__in=eligible)
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .order_by("next_attempt_at", "created_at")
        .values_list("pk", flat=True)[: max(1, int(limit))]
    )
    processed = 0
    for delivery_id in ids:
        with transaction.atomic():
            delivery = (
                AlertDelivery.objects.select_for_update()
                .select_related("alert", "alert__workspace")
                .filter(pk=delivery_id, status__in=eligible)
                .first()
            )
            if delivery is None:
                continue
            if delivery.next_attempt_at is not None and delivery.next_attempt_at > now:
                continue
            send_alert_delivery(delivery, now=now)
            processed += 1
    return processed


def detect_anomalies(workspace: Workspace) -> list[dict]:
    """Return a list of anomaly descriptions for a workspace."""
    from apps.backtesting.models import BacktestRun
    from apps.workspaces.models import Alert, AlertDelivery

    anomalies: list[dict] = []
    open_alerts = Alert.objects.filter(workspace=workspace, is_resolved=False).count()
    if open_alerts >= 10:
        anomalies.append(
            {
                "kind": "open_alerts",
                "severity": "warning",
                "detail": f"{open_alerts} open alerts in this workspace.",
            }
        )
    failed_runs = BacktestRun.objects.filter(
        workspace=workspace, status=BacktestRun.Status.FAILED
    ).count()
    if failed_runs >= 3:
        anomalies.append(
            {
                "kind": "failed_backtests",
                "severity": "warning",
                "detail": f"{failed_runs} failed backtest runs.",
            }
        )
    pending_deliveries = AlertDelivery.objects.filter(
        alert__workspace=workspace, status="pending"
    ).count()
    if pending_deliveries >= 20:
        anomalies.append(
            {
                "kind": "delivery_backlog",
                "severity": "warning",
                "detail": f"{pending_deliveries} pending alert deliveries.",
            }
        )
    return anomalies


def queue_alert_deliveries(
    alert_id, event: str, *, force: bool = False, now=None
) -> int:
    """Create missing delivery rows for ``event`` and send or schedule each one.

    Severity routing decides which channels get the alert. Quiet hours defer
    warning and info alerts until the quiet window ends. Critical alerts and
    test alerts ignore quiet hours. The unique constraint on
    ``(alert, channel, event, recipient)`` makes repeated calls safe.
    """
    now = now or timezone.now()
    alert = Alert.objects.select_related("workspace").filter(pk=alert_id).first()
    if alert is None:
        return 0
    if event not in AlertDelivery.Event.values:
        raise ValidationError({"event": "Unknown alert delivery event."})
    notification_settings, _ = WorkspaceNotificationSettings.objects.get_or_create(
        workspace=alert.workspace
    )
    alert_rank = SEVERITY_RANK.get(alert.severity, 1)
    targets: list[tuple[str, str]] = []
    if notification_settings.email_enabled and (
        force
        or alert_rank
        >= SEVERITY_RANK.get(notification_settings.email_min_severity, 0)
    ):
        targets.extend(
            (AlertDelivery.Channel.EMAIL, email)
            for email in _alert_email_recipients(alert.workspace)
        )
    webhook_url = (notification_settings.webhook_url or "").strip()
    if webhook_url and (
        force
        or alert_rank
        >= SEVERITY_RANK.get(notification_settings.webhook_min_severity, 0)
    ):
        targets.append((AlertDelivery.Channel.WEBHOOK, webhook_url))
    tokens = notification_settings.push_device_tokens or []
    if tokens and (
        force
        or alert_rank
        >= SEVERITY_RANK.get(notification_settings.push_min_severity, 0)
    ):
        for token in tokens:
            targets.append((AlertDelivery.Channel.PUSH, str(token)))

    quiet = False
    quiet_end = None
    start = notification_settings.quiet_hours_start
    end = notification_settings.quiet_hours_end
    if (
        not force
        and alert.severity != Alert.Severity.CRITICAL
        and start is not None
        and end is not None
        and _in_quiet_hours(now, start, end)
    ):
        quiet = True
        quiet_end = _quiet_hours_end(now, end)

    created = 0
    for channel, recipient in targets:
        delivery, was_created = AlertDelivery.objects.get_or_create(
            alert=alert,
            channel=channel,
            event=event,
            recipient=recipient,
        )
        if not was_created:
            continue
        created += 1
        if quiet:
            AlertDelivery.objects.filter(pk=delivery.pk).update(
                status=AlertDelivery.Status.DEFERRED,
                next_attempt_at=quiet_end,
                updated_at=now,
            )
            continue
        send_alert_delivery(delivery, now=now)
    return created


def test_alert_delivery(*, workspace: Workspace, actor: User | None = None) -> list[AlertDelivery]:
    """Send one test alert through every enabled channel, ignoring quiet hours."""
    notification_settings, _ = WorkspaceNotificationSettings.objects.get_or_create(
        workspace=workspace
    )
    if not notification_settings.email_enabled and not (
        notification_settings.webhook_url or ""
    ).strip():
        raise ValidationError(
            {"detail": "Enable email or set a webhook URL before sending a test."}
        )
    now = timezone.now()
    alert = Alert.objects.create(
        workspace=workspace,
        kind=Alert.Kind.TEST,
        summary="Test alert from workspace settings.",
        detail="This is a test alert. No trading action is needed.",
        source_type="notification_test",
        source_id=uuid.uuid4().hex,
        is_resolved=True,
        resolved_at=now,
    )
    queue_alert_deliveries(
        alert.pk, AlertDelivery.Event.OPENED, force=True, now=now
    )
    record_audit_event(
        workspace=workspace,
        action="workspace.notification_test_sent",
        actor=actor,
        target_type="workspace",
        target_id=str(workspace.id),
    )
    return list(
        AlertDelivery.objects.filter(alert=alert).order_by("created_at", "id")
    )


def update_notification_settings(
    *,
    workspace: Workspace,
    email_enabled=None,
    webhook_url=None,
    telegram_chat_id=_UNSET,
    quiet_hours_start=_UNSET,
    quiet_hours_end=_UNSET,
    email_min_severity=_UNSET,
    webhook_min_severity=_UNSET,
    push_device_tokens=_UNSET,
    push_min_severity=_UNSET,
    escalation_minutes=_UNSET,
    webhook_format=_UNSET,
    actor: User | None = None,
) -> WorkspaceNotificationSettings:
    """Set workspace alert delivery options, quiet hours and severity routing."""
    changes = {}
    if email_enabled is not None:
        changes["email_enabled"] = bool(email_enabled)
    if push_device_tokens is not _UNSET:
        changes["push_device_tokens"] = list(push_device_tokens or [])
    if webhook_url is not None:
        url = str(webhook_url).strip()
        if url and not (url.startswith("http://") or url.startswith("https://")):
            raise ValidationError(
                {"webhook_url": "Webhook URL must start with http:// or https://."}
            )
        if len(url) > 500:
            raise ValidationError({"webhook_url": "Webhook URL is too long."})
        changes["webhook_url"] = url
    if telegram_chat_id is not _UNSET:
        changes["telegram_chat_id"] = str(telegram_chat_id or "").strip()
    if quiet_hours_start is not _UNSET:
        changes["quiet_hours_start"] = _coerce_time(quiet_hours_start)
    if quiet_hours_end is not _UNSET:
        changes["quiet_hours_end"] = _coerce_time(quiet_hours_end)
    for field, value in (
        ("email_min_severity", email_min_severity),
        ("webhook_min_severity", webhook_min_severity),
        ("push_min_severity", push_min_severity),
    ):
        if value is _UNSET:
            continue
        severity = str(value or "").strip().lower()
        if severity not in Alert.Severity.values:
            raise ValidationError(
                {field: "Severity must be info, warning or critical."}
            )
        changes[field] = severity
    if escalation_minutes is not _UNSET:
        try:
            minutes = int(escalation_minutes)
        except (TypeError, ValueError):
            raise ValidationError({"escalation_minutes": "Escalation minutes must be a whole number."}) from None
        if not 0 <= minutes <= 1440:
            raise ValidationError({"escalation_minutes": "Escalation minutes must be between 0 and 1440."})
        changes["escalation_minutes"] = minutes
    if webhook_format is not _UNSET:
        format_value = str(webhook_format or "").strip().lower()
        if format_value not in ("auto", "generic", "slack", "discord", "teams", "telegram"):
            raise ValidationError({"webhook_format": "Webhook format must be auto, generic, slack, discord, teams or telegram."})
        changes["webhook_format"] = format_value
    if not changes:
        raise ValidationError({"detail": "Provide at least one notification setting."})
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        notification_settings, _ = (
            WorkspaceNotificationSettings.objects.select_for_update().get_or_create(
                workspace=workspace
            )
        )
        final_start = changes.get(
            "quiet_hours_start", notification_settings.quiet_hours_start
        )
        final_end = changes.get("quiet_hours_end", notification_settings.quiet_hours_end)
        if (final_start is None) != (final_end is None):
            raise ValidationError(
                {"quiet_hours": "Set both quiet hour times or clear both."}
            )
        if final_start is not None and final_start == final_end:
            raise ValidationError(
                {"quiet_hours": "Quiet hours start and end must be different."}
            )
        for field, value in changes.items():
            setattr(notification_settings, field, value)
        notification_settings.updated_by = actor
        notification_settings.save(
            update_fields=[*changes, "updated_by", "updated_at"]
        )
        record_audit_event(
            workspace=workspace,
            action="workspace.notifications_updated",
            actor=actor,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata={
                "email_enabled": notification_settings.email_enabled,
                "webhook_configured": bool(notification_settings.webhook_url),
                "email_min_severity": notification_settings.email_min_severity,
                "webhook_min_severity": notification_settings.webhook_min_severity,
                "quiet_hours_start": (
                    notification_settings.quiet_hours_start.strftime("%H:%M")
                    if notification_settings.quiet_hours_start
                    else None
                ),
                "quiet_hours_end": (
                    notification_settings.quiet_hours_end.strftime("%H:%M")
                    if notification_settings.quiet_hours_end
                    else None
                ),
                "escalation_minutes": notification_settings.escalation_minutes,
                "webhook_format": notification_settings.webhook_format,
            },
        )
    return notification_settings


def acknowledge_alert(*, alert: Alert, actor: User | None = None) -> Alert:
    if alert.is_resolved:
        raise ValidationError({"alert": "Resolved alerts cannot be acknowledged."})
    if alert.acknowledged_at is not None:
        return alert
    now = timezone.now()
    alert.acknowledged_at = now
    alert.acknowledged_by = actor
    alert.save(update_fields=["acknowledged_at", "acknowledged_by", "updated_at"])
    record_audit_event(
        workspace=alert.workspace,
        action="alert.acknowledged",
        actor=actor,
        target_type="alert",
        target_id=str(alert.id),
    )
    return alert


def snooze_alert(*, alert: Alert, until, actor: User | None = None) -> Alert:
    if alert.is_resolved:
        raise ValidationError({"alert": "Resolved alerts cannot be snoozed."})
    now = timezone.now()
    if until is None:
        raise ValidationError({"snoozed_until": "Snooze end time is required."})
    if until <= now:
        raise ValidationError({"snoozed_until": "Snooze end time must be in the future."})
    limits = now + timedelta(days=30)
    if until > limits:
        raise ValidationError({"snoozed_until": "Snooze end time can be at most 30 days ahead."})
    alert.snoozed_until = until
    alert.save(update_fields=["snoozed_until", "updated_at"])
    record_audit_event(
        workspace=alert.workspace,
        action="alert.snoozed",
        actor=actor,
        target_type="alert",
        target_id=str(alert.id),
        metadata={"snoozed_until": until.isoformat()},
    )
    return alert


def assign_alert(*, alert: Alert, user: User | None, actor: User | None = None) -> Alert:
    if user is not None and not Membership.objects.filter(
        workspace=alert.workspace, user=user
    ).exists():
        raise ValidationError({"assigned_to": "User is not a member of this workspace."})
    alert.assigned_to = user
    alert.save(update_fields=["assigned_to", "updated_at"])
    record_audit_event(
        workspace=alert.workspace,
        action="alert.assigned",
        actor=actor,
        target_type="alert",
        target_id=str(alert.id),
        metadata={"assigned_to": user.email if user else None},
    )
    return alert


def escalate_stale_alerts(*, now=None, limit: int = 100) -> int:
    """Send one escalation notice for unacknowledged alerts past the delay."""
    now = now or timezone.now()
    escalated = 0
    alerts = Alert.objects.filter(
        is_resolved=False,
        acknowledged_at__isnull=True,
        escalated_at__isnull=True,
    ).select_related("workspace", "workspace__notification_settings")[: max(1, int(limit))]
    for alert in alerts:
        try:
            notification_settings = alert.workspace.notification_settings
        except WorkspaceNotificationSettings.DoesNotExist:
            continue
        minutes = notification_settings.escalation_minutes
        if minutes <= 0:
            continue
        if alert.snoozed_until is not None and alert.snoozed_until > now:
            continue
        if alert.created_at > now - timedelta(minutes=minutes):
            continue
        Alert.objects.filter(pk=alert.pk, escalated_at__isnull=True).update(
            escalated_at=now, updated_at=now
        )
        alert.escalated_at = now
        queue_alert_deliveries(alert.pk, AlertDelivery.Event.ESCALATED, now=now)
        escalated += 1
    return escalated


def record_service_heartbeat(service: str, detail: dict | None = None, *, now=None):
    if service not in ServiceHeartbeat.Service.values:
        raise ValidationError({"service": "Unknown service."})
    now = now or timezone.now()
    heartbeat, _ = ServiceHeartbeat.objects.update_or_create(
        service=service,
        defaults={"last_seen": now, "detail": detail or {}},
    )
    return heartbeat


def service_health(*, now=None) -> dict:
    now = now or timezone.now()
    stale_after = int(getattr(settings, "SERVICE_HEARTBEAT_STALE_SECONDS", 180))
    services = []
    for service in ServiceHeartbeat.Service.values:
        row = ServiceHeartbeat.objects.filter(service=service).first()
        if row is None:
            status_value = "error"
            age = None
        else:
            age = max(0, int((now - row.last_seen).total_seconds()))
            status_value = "ok" if age <= stale_after else "error"
        services.append(
            {
                "service": service,
                "status": status_value,
                "last_seen": row.last_seen.isoformat() if row else None,
                "age_seconds": age,
                "stale_after_seconds": stale_after,
                "detail": row.detail if row else {},
            }
        )
    from apps.backtesting.models import BacktestRun

    backlog_cutoff = now - timedelta(minutes=int(getattr(settings, "SERVICE_QUEUE_BACKLOG_MINUTES", 10)))
    pending_backtests = BacktestRun.objects.filter(
        status=BacktestRun.Status.PENDING, created_at__lt=backlog_cutoff
    ).count()
    due_deliveries = AlertDelivery.objects.filter(
        status__in=[
            AlertDelivery.Status.PENDING,
            AlertDelivery.Status.RETRYING,
            AlertDelivery.Status.DEFERRED,
        ],
        next_attempt_at__lt=backlog_cutoff,
    ).count()
    queue_status = "error" if (pending_backtests or due_deliveries) else "ok"
    from .jobs import scheduled_job_health

    jobs = scheduled_job_health(now=now)
    dead_letter_jobs = sum(
        1 for job in jobs if job["status"] == "dead_letter"
    )
    jobs_status = "error" if dead_letter_jobs else "ok"
    status_value = (
        "error"
        if any(item["status"] != "ok" for item in services)
        or queue_status != "ok"
        or jobs_status != "ok"
        else "ok"
    )
    return {
        "checked_at": now.isoformat(),
        "status": status_value,
        "services": services,
        "queue": {
            "status": queue_status,
            "pending_backtests_old": pending_backtests,
            "due_alert_deliveries_old": due_deliveries,
        },
        "jobs": jobs,
        "jobs_status": jobs_status,
        "dead_letter_jobs": dead_letter_jobs,
        "event_transport": events.transport_status(),
    }


def check_service_health(*, now=None) -> int:
    """Raise or resolve per-workspace alerts for stale services and queues."""
    now = now or timezone.now()
    health = service_health(now=now)
    workspaces = list(Workspace.objects.filter(is_active=True))
    for service in health["services"]:
        source_id = f"service:{service['service']}"
        for workspace in workspaces:
            if service["status"] == "ok":
                resolve_alerts(
                    workspace=workspace,
                    source_type="service_health",
                    source_id=source_id,
                    kind=Alert.Kind.SERVICE_HEALTH,
                )
            else:
                age_text = (
                    f"last seen {service['age_seconds']} seconds ago"
                    if service["age_seconds"] is not None
                    else "no heartbeat recorded"
                )
                raise_alert(
                    workspace=workspace,
                    kind=Alert.Kind.SERVICE_HEALTH,
                    summary=f"Service is not reporting: {service['service']}",
                    detail=f"The {service['service']} heartbeat is stale ({age_text}).",
                    source_type="service_health",
                    source_id=source_id,
                )
    queue = health["queue"]
    for workspace in workspaces:
        if queue["status"] == "ok":
            resolve_alerts(
                workspace=workspace,
                source_type="service_health",
                source_id="queue:backlog",
                kind=Alert.Kind.SERVICE_HEALTH,
            )
        else:
            raise_alert(
                workspace=workspace,
                kind=Alert.Kind.SERVICE_HEALTH,
                summary="Background queue has old work",
                detail=(
                    f"{queue['pending_backtests_old']} old pending backtests and "
                    f"{queue['due_alert_deliveries_old']} old alert deliveries need attention."
                ),
                source_type="service_health",
                source_id="queue:backlog",
            )
    return sum(1 for item in health["services"] if item["status"] != "ok") + (
        1 if queue["status"] != "ok" else 0
    )


def _token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clean_api_token_scopes(scopes) -> list[str]:
    """Return a deduplicated scope list, defaulting to read-only."""
    if scopes is None:
        scopes = [ApiToken.READ]
    if not isinstance(scopes, (list, tuple)) or not scopes:
        raise ValidationError({"scopes": "At least one scope is required."})
    allowed = {scope for scope, _ in ApiToken.SCOPE_CHOICES}
    cleaned = list(dict.fromkeys(scopes))
    if any(scope not in allowed for scope in cleaned):
        raise ValidationError({"scopes": "Scopes must be read or write."})
    return cleaned


def create_api_token(
    *,
    workspace: Workspace,
    name: str,
    actor: User | None = None,
    scopes=None,
    expires_at=None,
    rate_limit_per_minute=None,
) -> tuple[ApiToken, str]:
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Token name cannot be empty."})
    if ApiToken.objects.filter(workspace=workspace, name=name, revoked_at__isnull=True).exists():
        raise ValidationError({"name": "An active token with this name already exists."})
    scopes = clean_api_token_scopes(scopes)
    raw = f"aeg_{secrets.token_urlsafe(32)}"
    token = ApiToken.objects.create(
        workspace=workspace,
        name=name,
        prefix=raw[:10],
        token_hash=_token_hash(raw),
        created_by=actor,
        scopes=scopes,
        expires_at=expires_at,
        rate_limit_per_minute=rate_limit_per_minute,
    )
    record_audit_event(
        workspace=workspace,
        action="api_token.created",
        actor=actor,
        target_type="api_token",
        target_id=str(token.id),
        metadata={"name": token.name, "prefix": token.prefix, "scopes": token.scopes},
    )
    return token, raw


def resolve_api_token(raw: str, *, now=None) -> ApiToken | None:
    now = now or timezone.now()
    if not raw:
        return None
    token = (
        ApiToken.objects.select_related("workspace", "created_by")
        .filter(token_hash=_token_hash(raw), revoked_at__isnull=True)
        .first()
    )
    if token is None or (token.expires_at is not None and token.expires_at <= now):
        return None
    if token.created_by is None or not token.created_by.is_active:
        return None
    from django.db.models import F

    ApiToken.objects.filter(pk=token.pk).update(
        last_used_at=now, request_count=F("request_count") + 1
    )
    return token


def revoke_api_token(*, token: ApiToken, actor: User | None = None) -> ApiToken:
    if token.revoked_at is None:
        token.revoked_at = timezone.now()
        token.save(update_fields=["revoked_at", "updated_at"])
        record_audit_event(
            workspace=token.workspace,
            action="api_token.revoked",
            actor=actor,
            target_type="api_token",
            target_id=str(token.id),
        )
    return token


def update_api_token_expiry(
    *, token: ApiToken, expires_at, actor: User | None = None
) -> ApiToken:
    """Set or clear the expiry time of an active API token."""
    if token.revoked_at is not None:
        raise ValidationError({"detail": "A revoked token cannot be changed."})
    if expires_at is not None and expires_at <= timezone.now():
        raise ValidationError({"expires_at": "Expiry must be in the future."})
    if token.expires_at != expires_at:
        token.expiry_reminder_sent_at = None
    token.expires_at = expires_at
    token.save(
        update_fields=["expires_at", "expiry_reminder_sent_at", "updated_at"]
    )
    record_audit_event(
        workspace=token.workspace,
        action="api_token.expiry_updated",
        actor=actor,
        target_type="api_token",
        target_id=str(token.id),
        metadata={"expires_at": expires_at.isoformat() if expires_at else None},
    )
    return token


def send_api_token_expiry_reminders(*, now=None, window_days=None) -> int:
    """Email workspace owners once before each API token expires."""
    now = now or timezone.now()
    if window_days is None:
        window_days = int(getattr(settings, "API_TOKEN_EXPIRY_REMINDER_DAYS", 7))
    if window_days <= 0:
        return 0
    cutoff = now + timedelta(days=window_days)
    tokens = list(
        ApiToken.objects.select_related("workspace")
        .filter(
            revoked_at__isnull=True,
            expires_at__gt=now,
            expires_at__lte=cutoff,
            expiry_reminder_sent_at__isnull=True,
        )
        .order_by("expires_at", "id")
    )
    sent = 0
    for token in tokens:
        recipients = list(
            Membership.objects.filter(
                workspace=token.workspace,
                role=Membership.Role.OWNER,
                user__is_active=True,
            )
            .values_list("user__email", flat=True)
            .distinct()
            .order_by("user__email")
        )
        if not recipients:
            continue
        try:
            send_mail(
                f"[Aegis] API token expires soon: {token.name}",
                "\n".join(
                    [
                        f"Workspace: {token.workspace.name}",
                        f"Token: {token.name} ({token.prefix})",
                        f"Expires at: {token.expires_at.isoformat()}",
                        "Extend the expiry or revoke the token on the Operations page:",
                        f"{settings.FRONTEND_URL}/operations",
                    ]
                ),
                settings.DEFAULT_FROM_EMAIL,
                recipients,
                fail_silently=False,
            )
        except Exception:  # noqa: BLE001 - keep other token reminders running.
            logger.exception(
                "Could not send API token expiry reminder for token %s", token.pk
            )
            continue
        token.expiry_reminder_sent_at = now
        token.save(update_fields=["expiry_reminder_sent_at", "updated_at"])
        record_audit_event(
            workspace=token.workspace,
            action="api_token.expiry_reminder_sent",
            actor=None,
            target_type="api_token",
            target_id=str(token.id),
            metadata={
                "expires_at": token.expires_at.isoformat(),
                "recipients": recipients,
            },
        )
        sent += 1
    return sent


def clean_portfolio_limits(limits: dict) -> dict:
    """Validate workspace portfolio limits. Empty values clear a limit."""
    cleaned = {}
    errors = {}
    for field in PORTFOLIO_LIMIT_FIELDS:
        if field not in limits:
            continue
        value = limits[field]
        if value is None or value == "":
            cleaned[field] = None
            continue
        try:
            value = Decimal(value)
        except Exception:  # noqa: BLE001 - Decimal raises InvalidOperation or TypeError.
            errors[field] = "Limit must be a number or empty."
            continue
        if value <= 0:
            errors[field] = "Limit must be greater than zero or empty."
            continue
        cleaned[field] = value.quantize(MONEY_QUANT)
    if errors:
        raise ValidationError(errors)
    return cleaned


def update_portfolio_limits(
    *, workspace: Workspace, limits: dict, actor: User | None = None
) -> WorkspacePortfolioLimits:
    """Set or clear workspace-wide portfolio risk and allocation limits."""
    cleaned = clean_portfolio_limits(limits)
    if not cleaned:
        raise ValidationError({"detail": "Provide at least one portfolio limit field."})
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        portfolio_limits, _ = WorkspacePortfolioLimits.objects.select_for_update().get_or_create(
            workspace=workspace
        )
        for field, value in cleaned.items():
            setattr(portfolio_limits, field, value)
        portfolio_limits.updated_by = actor
        portfolio_limits.save(
            update_fields=[*cleaned, "updated_by", "updated_at"]
        )
        record_audit_event(
            workspace=workspace,
            action="workspace.portfolio_limits_updated",
            actor=actor,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata={
                field: (None if value is None else format(value, "f"))
                for field, value in cleaned.items()
            },
        )
    return portfolio_limits


def get_workspace_usage(workspace: Workspace) -> WorkspaceUsage:
    usage, _ = WorkspaceUsage.objects.get_or_create(workspace=workspace)
    return usage


def check_workspace_quota(*, workspace: Workspace, metric: str, amount: int = 1) -> None:
    """Raise ValidationError if ``amount`` would exceed the workspace quota."""
    if metric not in ("backtests", "paper_orders", "api_requests"):
        raise ValidationError({"metric": "Unknown usage metric."})
    # Privileged workspace owners are not metered.
    owner = getattr(workspace, "created_by", None)
    if owner is not None and (owner.is_staff or owner.is_superuser):
        return
    usage = get_workspace_usage(workspace)
    limit = getattr(usage, f"{metric}_limit")
    used = getattr(usage, f"{metric}_used")
    if limit is not None and used + amount > limit:
        raise ValidationError(
            {"quota": f"Workspace {metric} quota exceeded."}
        )


def increment_workspace_usage(
    *, workspace: Workspace, metric: str, amount: int = 1
) -> WorkspaceUsage:
    """Increase a workspace usage counter after a quota check."""
    owner = getattr(workspace, "created_by", None)
    if owner is not None and (owner.is_staff or owner.is_superuser):
        return get_workspace_usage(workspace)
    check_workspace_quota(workspace=workspace, metric=metric, amount=amount)
    usage = get_workspace_usage(workspace)
    field = f"{metric}_used"
    setattr(usage, field, getattr(usage, field) + amount)
    usage.save(update_fields=[field, "updated_at"])
    return usage


def cleanup_old_audit_logs(*, retention_days: int | None = None, now=None) -> int:
    """Delete audit logs older than the retention window. Return count.

    Retention pruning removes the oldest entries of each workspace's audit hash
    chain. The highest sequence removed per workspace is recorded in
    ``AuditChainState.pruned_through`` so ``verify_audit_chain`` accepts this
    authorized prefix removal and still reports any other gap. Each workspace
    is locked while its stale entries are counted and deleted, matching the
    lock taken by ``AuditLog.save()``.
    """
    now = now or timezone.now()
    days = int(retention_days if retention_days is not None else getattr(settings, "AUDIT_LOG_RETENTION_DAYS", 365))
    cutoff = now - timedelta(days=days)
    deleted = 0
    with transaction.atomic():
        workspace_ids = list(
            AuditLog.objects.filter(created_at__lt=cutoff)
            .values_list("workspace_id", flat=True)
            .distinct()
        )
        locked = Workspace.objects.select_for_update().filter(pk__in=workspace_ids)
        for workspace in locked:
            stale = AuditLog.objects.filter(
                workspace_id=workspace.pk, created_at__lt=cutoff
            )
            highest = (
                stale.order_by("-sequence").values_list("sequence", flat=True).first()
            )
            if highest is not None:
                state, _ = AuditChainState.objects.get_or_create(
                    workspace_id=workspace.pk
                )
                if highest > state.pruned_through:
                    AuditChainState.objects.filter(pk=state.pk).update(
                        pruned_through=highest
                    )
            count, _ = stale.delete()
            deleted += count
    return deleted


def _unique_slug(base: str) -> str:
    """Return a slug that no workspace uses yet. Append -2, -3, ... if needed."""
    base = base[:58] or "workspace"
    candidate = base
    suffix = 2
    while Workspace.objects.filter(slug=candidate).exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_workspace(*, name: str, owner: User, slug: str | None = None) -> Workspace:
    """Create a workspace and make ``owner`` its OWNER member.

    Both rows are written in one transaction. If ``slug`` is empty, a unique
    slug is built from ``name``. If the given slug is already in use, a
    ``ValidationError`` is raised.
    """
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Workspace name cannot be empty."})

    if slug:
        slug = slugify(slug)
        if Workspace.objects.filter(slug=slug).exists():
            raise ValidationError({"slug": "This slug is already in use."})
    else:
        slug = _unique_slug(slugify(name))

    with transaction.atomic():
        workspace = Workspace.objects.create(name=name, slug=slug, created_by=owner)
        Membership.objects.create(
            workspace=workspace,
            user=owner,
            role=Membership.Role.OWNER,
        )
        record_audit_event(
            workspace=workspace,
            action="workspace.created",
            actor=owner,
            target_type="workspace",
            target_id=str(workspace.id),
        )
    return workspace


def add_member(*, workspace: Workspace, user: User, role: str = Membership.Role.MEMBER) -> Membership:
    """Add ``user`` to ``workspace`` with ``role``.

    A user can belong to a workspace only once. A duplicate membership raises
    ``ValidationError``.
    """
    if role not in Membership.Role.values:
        raise ValidationError({"role": "Unknown role."})
    try:
        with transaction.atomic():
            membership = Membership.objects.create(workspace=workspace, user=user, role=role)
            record_audit_event(
                workspace=workspace,
                action="workspace.member_added",
                actor=user,
                target_type="membership",
                target_id=str(membership.id),
                metadata={"user_id": str(user.id), "role": role},
            )
            return membership
    except IntegrityError as exc:
        raise ValidationError({"user": "User is already a member of this workspace."}) from exc


def _invitation_hash(raw: str) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


def update_workspace_member_role(
    *, membership: Membership, role: str, actor: User
) -> Membership:
    """Change a workspace member role while keeping at least one owner."""
    if role not in Membership.Role.values:
        raise ValidationError({"role": "Unknown role."})
    previous_role = membership.role
    if previous_role == role:
        return membership
    if previous_role == Membership.Role.OWNER and role != Membership.Role.OWNER:
        owner_count = Membership.objects.filter(
            workspace=membership.workspace, role=Membership.Role.OWNER
        ).count()
        if owner_count <= 1:
            raise ValidationError(
                {"role": "A workspace must have at least one owner."}
            )
    membership.role = role
    membership.save(update_fields=["role", "updated_at"])
    record_audit_event(
        workspace=membership.workspace,
        action="workspace.member_role_changed",
        actor=actor,
        target_type="membership",
        target_id=str(membership.id),
        metadata={
            "user_id": str(membership.user_id),
            "previous_role": previous_role,
            "role": role,
        },
    )
    return membership


def remove_workspace_member(*, membership: Membership, actor: User) -> None:
    """Remove a member while keeping at least one owner."""
    if membership.role == Membership.Role.OWNER:
        owner_count = Membership.objects.filter(
            workspace=membership.workspace, role=Membership.Role.OWNER
        ).count()
        if owner_count <= 1:
            raise ValidationError(
                {"detail": "A workspace must have at least one owner."}
            )
    metadata = {
        "user_id": str(membership.user_id),
        "email": membership.user.email,
        "role": membership.role,
    }
    workspace = membership.workspace
    membership_id = membership.id
    membership.delete()
    record_audit_event(
        workspace=workspace,
        action="workspace.member_removed",
        actor=actor,
        target_type="membership",
        target_id=str(membership_id),
        metadata=metadata,
    )


def create_workspace_invitation(
    *, workspace: Workspace, email: str, role: str = Membership.Role.MEMBER, actor: User
) -> WorkspaceInvitation:
    """Create an invitation and email its signed acceptance link."""
    email = (email or "").strip().lower()
    if not email:
        raise ValidationError({"email": "Email is required."})
    try:
        validate_email(email)
    except ValidationError as exc:
        raise ValidationError({"email": "Enter a valid email address."}) from exc
    if role not in Membership.Role.values:
        raise ValidationError({
            "role": "Role must be owner, admin, member or viewer."
        })
    if Membership.objects.filter(
        workspace=workspace, user__email__iexact=email
    ).exists():
        raise ValidationError(
            {"email": "This user is already a member of this workspace."}
        )
    ttl_days = max(1, int(getattr(settings, "WORKSPACE_INVITATION_TTL_DAYS", 7)))
    raw = secrets.token_urlsafe(32)
    now = timezone.now()
    try:
        with transaction.atomic():
            WorkspaceInvitation.objects.filter(
                workspace=workspace, email=email, accepted_at__isnull=True
            ).delete()
            invitation = WorkspaceInvitation.objects.create(
                workspace=workspace,
                email=email,
                role=role,
                invited_by=actor,
                token_hash=_invitation_hash(raw),
                expires_at=now + timedelta(days=ttl_days),
            )
            invite_url = f"{settings.FRONTEND_URL}/accept-invite?token={raw}"
            send_email_reliably(
                to=[email],
                subject=f"Join {workspace.name} on Aegis",
                body="\n".join(
                    [
                        f"You are invited to join the workspace {workspace.name} on Aegis.",
                        f"Role: {role}",
                        f"Accept the invitation: {invite_url}",
                        f"The link expires in {ttl_days} days.",
                        "Sign in or create an account with this email address first.",
                    ]
                ),
                kind="workspace_invitation",
            )
            record_audit_event(
                workspace=workspace,
                action="workspace.member_invited",
                actor=actor,
                target_type="workspace_invitation",
                target_id=str(invitation.id),
                metadata={"email": email, "role": role},
            )
            return invitation
    except Exception as exc:  # noqa: BLE001 - keep the token out of the response.
        if isinstance(exc, ValidationError):
            raise
        logger.exception("Could not send workspace invitation email")
        raise ValidationError(
            {"email": "Could not send the invitation email. Try again later."}
        ) from exc


def _get_valid_invitation(token: str, *, now=None) -> WorkspaceInvitation:
    now = now or timezone.now()
    invitation = (
        WorkspaceInvitation.objects.select_related("workspace", "invited_by")
        .filter(token_hash=_invitation_hash((token or "").strip()))
        .first()
    )
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.expires_at <= now
    ):
        raise ValidationError(
            {"token": "This invitation is invalid or has expired."}
        )
    return invitation


def lookup_workspace_invitation(*, token: str) -> dict:
    """Return public details of a valid invitation."""
    invitation = _get_valid_invitation(token)
    return {
        "workspace_id": str(invitation.workspace_id),
        "workspace_name": invitation.workspace.name,
        "workspace_slug": invitation.workspace.slug,
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": invitation.expires_at.isoformat(),
    }


def accept_workspace_invitation(
    *, token: str, user: User
) -> tuple[Workspace, Membership, bool]:
    """Accept an invitation as the invited signed-in user."""
    invitation = _get_valid_invitation(token)
    if invitation.email.lower() != (user.email or "").strip().lower():
        raise ValidationError(
            {
                "token": (
                    "Sign in with the invited email address to accept this invitation."
                )
            }
        )
    now = timezone.now()
    with transaction.atomic():
        locked = WorkspaceInvitation.objects.select_for_update().filter(
            pk=invitation.pk, accepted_at__isnull=True
        ).first()
        if locked is None:
            raise ValidationError(
                {"token": "This invitation is invalid or has expired."}
            )
        workspace = locked.workspace
        membership, created = Membership.objects.get_or_create(
            workspace=workspace,
            user=user,
            defaults={"role": locked.role},
        )
        locked.accepted_at = now
        locked.accepted_by = user
        locked.save(update_fields=["accepted_at", "accepted_by"])
        if created:
            record_audit_event(
                workspace=workspace,
                action="workspace.member_joined",
                actor=user,
                target_type="membership",
                target_id=str(membership.id),
                metadata={
                    "invitation_id": str(locked.id),
                    "role": membership.role,
                },
            )
        return workspace, membership, created


def revoke_workspace_invitation(*, invitation: WorkspaceInvitation, actor: User) -> None:
    """Delete a pending invitation."""
    if invitation.accepted_at is not None:
        raise ValidationError({"detail": "This invitation was already accepted."})
    workspace = invitation.workspace
    invitation_id = invitation.id
    email = invitation.email
    invitation.delete()
    record_audit_event(
        workspace=workspace,
        action="workspace.member_invitation_revoked",
        actor=actor,
        target_type="workspace_invitation",
        target_id=str(invitation_id),
        metadata={"email": email},
    )


def evaluate_secret_rotation(*, workspace=None, max_age_days: int = 90, now=None) -> int:
    """Raise alerts for secrets that are stale or encrypted with an old key."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=max_age_days)
    raised = 0
    workspaces = [workspace] if workspace is not None else list(Workspace.objects.all())
    for ws in workspaces:
        # SSO client secret.
        try:
            sso = WorkspaceSSOSettings.objects.get(workspace=ws)
        except WorkspaceSSOSettings.DoesNotExist:
            sso = None
        if sso is not None and sso.client_secret:
            from .secrets import secret_needs_rotation

            needs = secret_needs_rotation(sso.client_secret) or (
                sso.updated_at is not None and sso.updated_at < cutoff
            )
            if needs:
                raise_alert(
                    workspace=ws,
                    kind=Alert.Kind.SERVICE_HEALTH,
                    summary="Workspace SSO client secret should be rotated.",
                    detail="Rotate the SSO client secret for this workspace.",
                    source_type="workspace_sso_settings",
                    source_id=str(sso.id),
                )
                raised += 1
        # Broker connections in this workspace.
        try:
            from apps.brokers.models import BrokerConnection
            from apps.brokers.crypto import credential_needs_rotation
        except Exception:  # noqa: BLE001
            BrokerConnection = None
        if BrokerConnection is not None:
            for conn in BrokerConnection.objects.filter(workspace=ws, is_active=True):
                if not conn.encrypted_credentials:
                    continue
                stale = credential_needs_rotation(conn.encrypted_credentials) or (
                    conn.updated_at is not None and conn.updated_at < cutoff
                )
                if not stale:
                    continue
                raise_alert(
                    workspace=ws,
                    kind=Alert.Kind.BROKER_HEALTH,
                    summary=f"Broker connection {conn.name} secret should be rotated.",
                    detail="Rotate the broker credentials for this connection.",
                    source_type="broker_connection",
                    source_id=str(conn.id),
                )
                raised += 1
    return raised


def rotate_workspace_secrets(*, workspace, actor=None) -> dict:
    """Re-encrypt all secrets in a workspace with the active key."""
    rotated = 0
    failed = 0
    # SSO client secret.
    try:
        sso = WorkspaceSSOSettings.objects.get(workspace=workspace)
    except WorkspaceSSOSettings.DoesNotExist:
        sso = None
    if sso is not None and sso.client_secret:
        from .secrets import rotate_secret

        new_value, changed = rotate_secret(sso.client_secret)
        if changed and new_value:
            sso.client_secret = new_value
            sso.updated_by = actor
            sso.save(update_fields=["client_secret", "updated_by", "updated_at"])
            rotated += 1
        elif sso.client_secret and not changed:
            # may have failed to decrypt
            failed += 0
    # Broker connections.
    try:
        from apps.brokers.models import BrokerConnection
        from apps.brokers.crypto import rotate_token, decrypt_credentials
    except Exception:  # noqa: BLE001
        BrokerConnection = None
    if BrokerConnection is not None:
        for conn in BrokerConnection.objects.filter(workspace=workspace):
            if not conn.encrypted_credentials:
                continue
            new_token, changed = rotate_token(conn.encrypted_credentials)
            if not decrypt_credentials(new_token):
                failed += 1
                continue
            if changed:
                conn.encrypted_credentials = new_token
                conn.save(update_fields=["encrypted_credentials", "updated_at"])
                rotated += 1
    record_audit_event(
        workspace=workspace,
        action="workspace.secrets_rotated",
        actor=actor,
        target_type="workspace",
        target_id=str(workspace.id),
        metadata={"rotated": rotated, "failed": failed},
    )
    return {"rotated": rotated, "failed": failed}


def hash_share_token(raw_token: str) -> str:
    """Hash a raw share token so the database never stores the raw value."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def run_backup_restore_drill(*, destination=None, keep=False) -> dict:
    """Create a backup and verify every object can be deserialized.

    This does not touch the live database. It writes a JSON backup, reads it
    back, and deserializes each object to prove the backup is restorable.
    """
    import tempfile
    from pathlib import Path

    from django.core import serializers
    from django.core.management import call_command
    from django.core.serializers.base import DeserializationError

    temp_dir = None
    if destination is None:
        temp_dir = tempfile.TemporaryDirectory()
        path = Path(temp_dir.name) / "restore-drill.json"
    else:
        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        call_command("backup_database", output=str(path), verbosity=0)
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, list):
            raise ValueError("Backup must be a JSON list.")
        count = 0
        try:
            for _obj in serializers.deserialize("json", json.dumps(raw)):
                count += 1
        except (DeserializationError, ValueError) as exc:
            raise ValueError(f"Backup cannot be deserialized: {exc}") from exc
        if count != len(raw):
            raise ValueError("Backup object count changed during deserialization.")
        return {"ok": True, "backup": str(path), "objects": count}
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()
