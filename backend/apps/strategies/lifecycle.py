"""Sandbox run lifecycle maintenance (ADR 0052).

A runner process can die between creating a ``running`` ``SandboxRunRecord``
and finishing it, and a crashed app worker can leave a ``SandboxSlot`` row
behind. Expired slots are ignored by quota checks and stale runs are closed
before a new run in the same workspace, but without a scheduled sweep those
rows stay visible in run history, metrics and runner health until the next run
happens. This module closes stale runs and removes expired slots, both on a
schedule and opportunistically from the runner service.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.workspaces.services import record_audit_event

from .models import SandboxRunRecord, SandboxSlot

logger = logging.getLogger(__name__)

STALE_RUN_ERROR = "Sandbox run expired before it finished."


def stale_run_cutoff(now=None):
    """Return the oldest ``started_at`` a running run may still have."""
    now = now or timezone.now()
    return now - timedelta(seconds=settings.SANDBOX_RUNNER_STALE_AFTER_SECONDS)


def audit_sandbox_run(workspace, record, *, action: str, extra: dict | None = None) -> None:
    """Record one ``sandbox_run.*`` audit event for ``record``."""
    duration_ms = None
    if record.finished_at is not None:
        duration_ms = max(
            0, int((record.finished_at - record.started_at).total_seconds() * 1000)
        )
    metadata = {"status": record.status, "workspace_id": str(workspace.id)}
    if record.strategy_version_id:
        metadata["strategy_version_id"] = str(record.strategy_version_id)
    if record.trigger:
        metadata["trigger"] = record.trigger
    if duration_ms is not None:
        metadata["duration_ms"] = duration_ms
    if record.error:
        metadata["error"] = record.error[:200]
    if extra:
        metadata.update(extra)
    record_audit_event(
        workspace=workspace,
        action=action,
        actor=None,
        target_type="sandbox_run",
        target_id=str(record.id),
        metadata=metadata,
    )


def expire_stale_runs(*, now=None, workspace=None) -> int:
    """Fail running sandbox runs older than the stale limit.

    Returns how many runs were expired. Each run is re-checked under a row lock
    so a run that finishes at the same moment is left alone. When ``workspace``
    is given only that workspace is checked; otherwise every workspace is.
    """
    now = now or timezone.now()
    cutoff = stale_run_cutoff(now)
    queryset = SandboxRunRecord.objects.filter(
        status=SandboxRunRecord.Status.RUNNING,
        started_at__lt=cutoff,
    )
    if workspace is not None:
        queryset = queryset.filter(workspace=workspace)
    expired = 0
    for record in list(queryset):
        with transaction.atomic():
            locked = (
                SandboxRunRecord.objects.select_for_update()
                .filter(
                    pk=record.pk,
                    status=SandboxRunRecord.Status.RUNNING,
                    started_at__lt=cutoff,
                )
                .first()
            )
            if locked is None:
                continue
            locked.status = SandboxRunRecord.Status.FAILED
            locked.error = STALE_RUN_ERROR
            locked.finished_at = now
            locked.save(update_fields=["status", "error", "finished_at"])
            audit_sandbox_run(
                locked.workspace,
                locked,
                action="sandbox_run.failed",
                extra={"expired": True},
            )
            expired += 1
    return expired


def clear_expired_slots(*, now=None) -> int:
    """Delete sandbox slot rows whose expiry has passed."""
    now = now or timezone.now()
    deleted, _ = SandboxSlot.objects.filter(expires_at__lte=now).delete()
    return deleted


def reap_stale_sandbox_runs(*, now=None) -> dict:
    """Expire stale running runs and clear expired slots in one pass."""
    now = now or timezone.now()
    expired_runs = expire_stale_runs(now=now)
    expired_slots = clear_expired_slots(now=now)
    if expired_runs or expired_slots:
        logger.info(
            "Reaped %s stale sandbox run(s) and %s expired sandbox slot(s).",
            expired_runs,
            expired_slots,
        )
    return {"expired_runs": expired_runs, "expired_slots": expired_slots}
