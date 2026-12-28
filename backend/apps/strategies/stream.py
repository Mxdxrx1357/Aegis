"""Server-sent events for a strategy version's live approval status."""

import time

from apps.events import notify as notify_change
from apps.sse import snapshot_events

from .models import StrategyVersionApproval


def notify_approval_changed(version_id) -> None:
    notify_change(f"approval:{version_id}")


def _approval_payload(version) -> dict:
    approval = None
    try:
        approval = version.live_approval
    except StrategyVersionApproval.DoesNotExist:
        approval = None
    if approval is None:
        return {"status": "not_requested", "version_id": str(version.id)}
    return {
        "version_id": str(version.id),
        "status": approval.status,
        "content_hash": approval.content_hash,
        "requested_by": getattr(approval.requested_by, "email", None),
        "requested_at": approval.requested_at.isoformat() if approval.requested_at else None,
        "approved_by": getattr(approval.approved_by, "email", None),
        "approved_at": approval.approved_at.isoformat() if approval.approved_at else None,
        "rejection_reason": approval.rejection_reason,
    }


def version_approval_stream_events(version, *, max_events=0, poll_interval=3.0, heartbeat_every=15.0, sleep=time.sleep, clock=time.monotonic):
    return snapshot_events(
        f"approval:{version.pk}",
        lambda: _approval_payload(version),
        max_events=max_events,
        poll_interval=poll_interval,
        heartbeat_every=heartbeat_every,
        sleep=sleep,
        clock=clock,
    )
