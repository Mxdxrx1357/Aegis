"""Server-sent events for a strategy version's live approval status."""

import json
import time

from apps.events import current_version, notify as notify_change, wait_for_change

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
    topic = f"approval:{version.pk}"
    last_payload = None
    last_sent_at = clock()
    sent = 0
    while True:
        version_number = current_version(topic)
        try:
            payload = _approval_payload(version)
            serialized = json.dumps(payload, default=str)
            if serialized != last_payload:
                last_payload = serialized
                yield "event: snapshot\ndata: " + serialized + "\n\n"
                sent += 1
                last_sent_at = clock()
                if max_events and sent >= max_events:
                    return
            elif clock() - last_sent_at >= heartbeat_every:
                yield ": ping\n\n"
                last_sent_at = clock()
        except Exception as exc:  # noqa: BLE001
            yield "event: error\ndata: " + json.dumps({"detail": str(exc)}) + "\n\n"
        if poll_interval <= 0:
            sleep(poll_interval)
        else:
            wait_for_change(topic, version_number, poll_interval)
