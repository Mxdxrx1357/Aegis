"""Workspace business rules.

Views and other apps call these functions. They keep the models and the
membership rules together in one place.
"""

import json
import logging
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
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


def _deliver(delivery: AlertDelivery) -> None:
    try:
        if delivery.channel == AlertDelivery.Channel.EMAIL:
            _deliver_email(delivery)
        elif delivery.channel == AlertDelivery.Channel.WEBHOOK:
            _deliver_webhook(delivery)
        else:
            raise ValueError("Unknown alert delivery channel.")
    except Exception as exc:  # noqa: BLE001 - one failed channel must not stop others.
        logger.warning("Alert delivery %s failed: %s", delivery.pk, exc)
        AlertDelivery.objects.filter(pk=delivery.pk).update(
            status=AlertDelivery.Status.FAILED,
            error=str(exc)[:500],
            updated_at=timezone.now(),
        )
        return
    AlertDelivery.objects.filter(pk=delivery.pk).update(
        status=AlertDelivery.Status.SENT,
        error="",
        sent_at=timezone.now(),
        updated_at=timezone.now(),
    )


def queue_alert_deliveries(alert_id, event: str) -> int:
    """Create missing delivery rows for ``event`` and send each one once.

    The unique constraint on ``(alert, channel, event, recipient)`` makes
    repeated alert updates and repeated resolve calls safe.
    """
    alert = Alert.objects.select_related("workspace").filter(pk=alert_id).first()
    if alert is None:
        return 0
    if event not in AlertDelivery.Event.values:
        raise ValidationError({"event": "Unknown alert delivery event."})
    notification_settings, _ = WorkspaceNotificationSettings.objects.get_or_create(
        workspace=alert.workspace
    )
    targets: list[tuple[str, str]] = []
    if notification_settings.email_enabled:
        targets.extend(
            (AlertDelivery.Channel.EMAIL, email)
            for email in _alert_email_recipients(alert.workspace)
        )
    webhook_url = (notification_settings.webhook_url or "").strip()
    if webhook_url:
        targets.append((AlertDelivery.Channel.WEBHOOK, webhook_url))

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
        _deliver(delivery)
    return created


def update_notification_settings(
    *,
    workspace: Workspace,
    email_enabled=None,
    webhook_url=None,
    actor: User | None = None,
) -> WorkspaceNotificationSettings:
    """Set workspace alert delivery options."""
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
    if not changes:
        raise ValidationError({"detail": "Provide at least one notification setting."})
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        notification_settings, _ = (
            WorkspaceNotificationSettings.objects.select_for_update().get_or_create(
                workspace=workspace
            )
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
