"""Workspace business rules.

Views and other apps call these functions. They keep the models and the
membership rules together in one place.
"""

import json
import logging
import urllib.request
import uuid
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import User

from .models import (
    PORTFOLIO_LIMIT_FIELDS,
    Alert,
    AlertDelivery,
    AuditLog,
    Membership,
    Workspace,
    WorkspaceNotificationSettings,
    WorkspacePortfolioLimits,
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
    state = "RESOLVED" if delivery.event == AlertDelivery.Event.RESOLVED else "OPEN"
    subject = f"[Aegis] {state}: {alert.summary}"
    lines = [
        f"Workspace: {alert.workspace.name}",
        f"Alert: {alert.kind} ({state.lower()})",
        f"Summary: {alert.summary}",
        f"Detail: {alert.detail or 'None'}",
    ]
    if alert.resolved_at is not None:
        lines.append(f"Resolved at: {alert.resolved_at.isoformat()}")
    lines.append(f"Operations page: {settings.FRONTEND_URL}/operations")
    send_mail(
        subject,
        "\n".join(lines),
        settings.DEFAULT_FROM_EMAIL,
        [delivery.recipient],
        fail_silently=False,
    )


def _deliver_webhook(delivery: AlertDelivery) -> None:
    alert = delivery.alert
    payload = {
        "event": delivery.event,
        "alert_id": str(alert.pk),
        "workspace_id": str(alert.workspace_id),
        "kind": alert.kind,
        "summary": alert.summary,
        "detail": alert.detail,
        "source_type": alert.source_type,
        "source_id": alert.source_id,
        "is_resolved": alert.is_resolved,
        "created_at": alert.created_at.isoformat(),
        "updated_at": alert.updated_at.isoformat(),
        "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
    }
    request = urllib.request.Request(
        delivery.recipient,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Aegis-Alerts/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(
        request, timeout=settings.ALERT_WEBHOOK_TIMEOUT_SECONDS
    ) as response:
        status = getattr(response, "status", 200)
        if status >= 400:
            raise RuntimeError(f"Webhook returned HTTP {status}.")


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
    quiet_hours_start=_UNSET,
    quiet_hours_end=_UNSET,
    email_min_severity=_UNSET,
    webhook_min_severity=_UNSET,
    actor: User | None = None,
) -> WorkspaceNotificationSettings:
    """Set workspace alert delivery options, quiet hours and severity routing."""
    changes = {}
    if email_enabled is not None:
        changes["email_enabled"] = bool(email_enabled)
    if webhook_url is not None:
        url = str(webhook_url).strip()
        if url and not (url.startswith("http://") or url.startswith("https://")):
            raise ValidationError(
                {"webhook_url": "Webhook URL must start with http:// or https://."}
            )
        if len(url) > 500:
            raise ValidationError({"webhook_url": "Webhook URL is too long."})
        changes["webhook_url"] = url
    if quiet_hours_start is not _UNSET:
        changes["quiet_hours_start"] = _coerce_time(quiet_hours_start)
    if quiet_hours_end is not _UNSET:
        changes["quiet_hours_end"] = _coerce_time(quiet_hours_end)
    for field, value in (
        ("email_min_severity", email_min_severity),
        ("webhook_min_severity", webhook_min_severity),
    ):
        if value is _UNSET:
            continue
        severity = str(value or "").strip().lower()
        if severity not in Alert.Severity.values:
            raise ValidationError(
                {field: "Severity must be info, warning or critical."}
            )
        changes[field] = severity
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
            },
        )
    return notification_settings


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
