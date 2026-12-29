"""Write helpers for the unified event journal.

``record_event`` is called from inside the business transaction that produced
the event, so a rolled back order or fill also rolls back its journal rows.
When the writer supplies ``event_key``, the same ``(source, event_type,
event_key)`` resolves to the existing row instead of creating a duplicate, which
makes retries, duplicate deliveries and worker restarts idempotent.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import JournalEvent

# Fixed namespace for deterministic ids derived from event keys and
# correlation parts. Never change it: ids already stored depend on it.
DOMAIN_NAMESPACE = uuid.UUID("7c1d8a2e-3b4f-5a6c-8d9e-0f1a2b3c4d5e")


def _decimal_text(value) -> str:
    text = format(Decimal(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def _timestamp_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_timezone.utc)
    return value.astimezone(dt_timezone.utc).isoformat().replace("+00:00", "Z")


def json_safe(value):
    """Convert model values into canonical JSON-safe payload values."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return _decimal_text(value)
    if isinstance(value, datetime):
        return _timestamp_text(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return str(value)


def deterministic_id(*parts) -> uuid.UUID:
    """Return the stable UUID derived from ``parts`` inside the journal namespace."""
    return uuid.uuid5(DOMAIN_NAMESPACE, ":".join(str(part) for part in parts))


def correlation_id_for(*parts) -> uuid.UUID:
    """Return the stable correlation id for one logical decision."""
    return deterministic_id("correlation", *parts)


def record_event_once(
    *,
    event_type: str,
    source: str,
    payload=None,
    occurred_at=None,
    correlation_id=None,
    aggregate_type: str = "",
    aggregate_id: str = "",
    workspace=None,
    workspace_id=None,
    event_key: str = "",
    schema_version: int = 1,
    processing_status: str | None = None,
    error: str = "",
    event_id=None,
) -> tuple[JournalEvent, bool]:
    """Record one event and return ``(event, created)``.

    A duplicate ``event_key`` or ``event_id`` returns the existing row with
    ``created=False`` instead of adding a second copy.
    """
    event_type = str(event_type or "").strip()
    source = str(source or "").strip()
    if not event_type:
        raise ValueError("Journal event_type must not be empty.")
    if not source:
        raise ValueError("Journal event source must not be empty.")
    if len(event_key) > 200:
        raise ValueError("Journal event_key must be 200 characters or less.")
    if occurred_at is None:
        occurred_at = timezone.now()
    if timezone.is_naive(occurred_at):
        raise ValueError("Journal occurred_at must be timezone-aware.")

    resolved_correlation = None
    if correlation_id is not None:
        try:
            resolved_correlation = uuid.UUID(str(correlation_id))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Journal correlation_id must be a UUID.") from exc

    if workspace is None and workspace_id is None:
        resolved_workspace_id = None
    elif workspace is not None:
        resolved_workspace_id = getattr(workspace, "pk", workspace)
    else:
        resolved_workspace_id = workspace_id

    if event_key:
        resolved_event_id = deterministic_id("event", source, event_type, event_key)
    elif event_id is not None:
        resolved_event_id = uuid.UUID(str(event_id))
    else:
        resolved_event_id = uuid.uuid4()

    try:
        with transaction.atomic():
            event = JournalEvent.objects.create(
                event_id=resolved_event_id,
                event_type=event_type,
                schema_version=int(schema_version),
                source=source,
                event_key=event_key,
                occurred_at=occurred_at,
                workspace_id=resolved_workspace_id,
                correlation_id=resolved_correlation,
                aggregate_type=(aggregate_type or "")[:40],
                aggregate_id=(aggregate_id or "")[:64],
                payload=json_safe(payload or {}),
                processing_status=processing_status or JournalEvent.ProcessingStatus.RECORDED,
                error=(error or "")[:300],
            )
        return event, True
    except IntegrityError:
        existing = JournalEvent.objects.filter(event_id=resolved_event_id).first()
        if existing is None and event_key:
            existing = JournalEvent.objects.filter(
                source=source, event_type=event_type, event_key=event_key
            ).first()
        if existing is None:
            raise
        return existing, False


def record_event(**kwargs) -> JournalEvent:
    """Record one event and return it (existing row for a duplicate key)."""
    event, _created = record_event_once(**kwargs)
    return event


def mark_event(event: JournalEvent, status: str, *, error: str = "") -> JournalEvent:
    """Set the processing status of an existing event without changing its payload."""
    if status not in JournalEvent.ProcessingStatus.values:
        raise ValueError(f"Unknown journal processing status: {status}.")
    now = timezone.now()
    fields = {"processing_status": status, "error": (error or "")[:300]}
    if status in (
        JournalEvent.ProcessingStatus.PROCESSED,
        JournalEvent.ProcessingStatus.FAILED,
    ):
        fields["processed_at"] = now
    JournalEvent.objects.filter(pk=event.pk).update(**fields)
    for name, value in fields.items():
        setattr(event, name, value)
    return event
