"""Server-sent events for the current user's active sessions."""

import json
import time

from apps.events import current_version, notify as notify_change, wait_for_change

from .models import UserSession


def notify_sessions_changed(user_id) -> None:
    notify_change(f"sessions:{user_id}")


def _sessions_payload(user) -> dict:
    sessions = UserSession.objects.filter(user=user).order_by("-last_seen_at", "-id")
    return {
        "sessions": [
            {
                "id": str(s.id),
                "ip_address": s.ip_address,
                "user_agent": s.user_agent,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "last_seen_at": s.last_seen_at.isoformat() if s.last_seen_at else None,
                "revoked_at": s.revoked_at.isoformat() if s.revoked_at else None,
                "revoked_reason": s.revoked_reason,
            }
            for s in sessions
        ]
    }


def session_stream_events(user, *, max_events=0, poll_interval=3.0, heartbeat_every=15.0, sleep=time.sleep, clock=time.monotonic):
    topic = f"sessions:{user.pk}"
    last_payload = None
    last_sent_at = clock()
    sent = 0
    while True:
        version = current_version(topic)
        try:
            payload = _sessions_payload(user)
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
            wait_for_change(topic, version, poll_interval)
