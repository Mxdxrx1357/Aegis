"""Server-sent events for the current user's active sessions."""

import time

from apps.events import notify as notify_change
from apps.sse import snapshot_events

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
    return snapshot_events(
        f"sessions:{user.pk}",
        lambda: _sessions_payload(user),
        max_events=max_events,
        poll_interval=poll_interval,
        heartbeat_every=heartbeat_every,
        sleep=sleep,
        clock=clock,
    )
