"""Send transactional email now and retry it later when SMTP fails."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import QueuedEmail

logger = logging.getLogger(__name__)


def _retry_delay_seconds(attempt: int) -> int:
    base = max(1, int(settings.EMAIL_OUTBOX_RETRY_BASE_SECONDS))
    maximum = max(base, int(settings.EMAIL_OUTBOX_RETRY_MAX_SECONDS))
    return min(base * (2 ** max(0, attempt - 1)), maximum)


def deliver_queued_email(email: QueuedEmail, *, now=None) -> bool:
    """Try one delivery and schedule a retry when the attempt fails."""
    now = now or timezone.now()
    attempt = email.attempt_count + 1
    recipients = [str(item).strip() for item in (email.recipients or []) if str(item).strip()]
    try:
        if not recipients:
            raise ValueError("Queued email has no recipients.")
        send_mail(
            email.subject,
            email.body,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
    except Exception as exc:  # noqa: BLE001 - keep the email queued for retry.
        logger.warning("Queued email %s failed: %s", email.pk, exc)
        maximum = max(1, int(email.max_attempts or settings.EMAIL_OUTBOX_MAX_ATTEMPTS))
        if attempt >= maximum:
            status_value = QueuedEmail.Status.FAILED
            next_attempt_at = None
        else:
            status_value = QueuedEmail.Status.PENDING
            next_attempt_at = now + timedelta(seconds=_retry_delay_seconds(attempt))
        QueuedEmail.objects.filter(pk=email.pk).update(
            status=status_value,
            last_error=str(exc)[:1000],
            attempt_count=attempt,
            last_attempt_at=now,
            next_attempt_at=next_attempt_at,
            updated_at=now,
        )
        email.status = status_value
        email.last_error = str(exc)[:1000]
        email.attempt_count = attempt
        email.last_attempt_at = now
        email.next_attempt_at = next_attempt_at
        return False
    QueuedEmail.objects.filter(pk=email.pk).update(
        status=QueuedEmail.Status.SENT,
        last_error="",
        attempt_count=attempt,
        last_attempt_at=now,
        next_attempt_at=None,
        sent_at=now,
        updated_at=now,
    )
    email.status = QueuedEmail.Status.SENT
    email.last_error = ""
    email.attempt_count = attempt
    email.last_attempt_at = now
    email.next_attempt_at = None
    email.sent_at = now
    return True


def send_email_reliably(
    *, to, subject: str, body: str, kind: str = "", now=None
) -> QueuedEmail:
    """Send email now. Keep it pending with retry when SMTP fails."""
    now = now or timezone.now()
    if isinstance(to, str):
        recipients = [to]
    else:
        recipients = list(to or [])
    recipients = [str(item).strip() for item in recipients if str(item).strip()]
    if not recipients:
        raise ValueError("At least one email recipient is required.")
    email = QueuedEmail.objects.create(
        kind=kind[:40],
        recipients=recipients,
        subject=subject[:255],
        body=body,
        max_attempts=max(1, int(settings.EMAIL_OUTBOX_MAX_ATTEMPTS)),
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    if recipients:
        deliver_queued_email(email, now=now)
    return email


def process_due_queued_emails(*, now=None, limit: int = 100) -> dict:
    """Retry pending emails whose next attempt time has arrived."""
    now = now or timezone.now()
    ids = list(
        QueuedEmail.objects.filter(status=QueuedEmail.Status.PENDING)
        .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
        .order_by("next_attempt_at", "created_at")
        .values_list("pk", flat=True)[: max(1, int(limit))]
    )
    result = {"processed": 0, "sent": 0, "pending": 0, "failed": 0}
    for email_id in ids:
        with transaction.atomic():
            email = (
                QueuedEmail.objects.select_for_update()
                .filter(pk=email_id, status=QueuedEmail.Status.PENDING)
                .first()
            )
            if email is None:
                continue
            if email.next_attempt_at is not None and email.next_attempt_at > now:
                continue
            result["processed"] += 1
            if deliver_queued_email(email, now=now):
                result["sent"] += 1
            elif email.status == QueuedEmail.Status.FAILED:
                result["failed"] += 1
            else:
                result["pending"] += 1
    return result
