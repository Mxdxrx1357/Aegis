"""Session idle timeout middleware."""

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone

from .models import UserSession
from .sessions import client_ip, idle_timeout, revoke_session_record

TOUCH_INTERVAL_SECONDS = 30


class SessionActivityMiddleware:
    """End idle or revoked sessions and record session activity."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return self.get_response(request)
        session = getattr(request, "session", None)
        session_key = getattr(session, "session_key", None)
        if not session_key:
            return self.get_response(request)
        now = timezone.now()
        tracked = UserSession.objects.filter(user=user, session_key=session_key).first()
        if tracked is None:
            tracked = UserSession.objects.create(
                user=user,
                session_key=session_key,
                user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:1000],
                ip_address=client_ip(request),
                last_seen_at=now,
            )
        elif tracked.revoked_at is not None:
            session.flush()
            if request.path.startswith("/api/"):
                return JsonResponse(
                    {
                        "detail": "This session has ended. Sign in again.",
                        "code": "session_revoked",
                    },
                    status=401,
                )
            return self.get_response(request)
        else:
            current_user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:1000]
            current_ip = client_ip(request)
            ip_changed = (
                getattr(settings, "SESSION_BIND_IP", False)
                and tracked.ip_address
                and tracked.ip_address != current_ip
            )
            user_agent_changed = (
                getattr(settings, "SESSION_BIND_USER_AGENT", True)
                and tracked.user_agent
                and tracked.user_agent != current_user_agent
            )
            if ip_changed or user_agent_changed:
                revoke_session_record(
                    tracked, UserSession.RevokeReason.SECURITY, now
                )
                session.flush()
                if request.path.startswith("/api/"):
                    return JsonResponse(
                        {
                            "detail": "This session ended because the device or network changed.",
                            "code": "session_security_event",
                        },
                        status=401,
                    )
                return self.get_response(request)
            timeout = idle_timeout()
            if timeout is not None and tracked.last_seen_at <= now - timeout:
                revoke_session_record(tracked, UserSession.RevokeReason.IDLE, now)
                session.flush()
                if request.path.startswith("/api/"):
                    return JsonResponse(
                        {
                            "detail": "Your session ended after inactivity. Sign in again.",
                            "code": "session_idle_timeout",
                        },
                        status=401,
                    )
                return self.get_response(request)
            if (now - tracked.last_seen_at).total_seconds() >= TOUCH_INTERVAL_SECONDS:
                tracked.last_seen_at = now
                tracked.user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:1000]
                tracked.ip_address = client_ip(request)
                tracked.save(
                    update_fields=["last_seen_at", "user_agent", "ip_address"]
                )
        return self.get_response(request)
