"""Active session tracking and idle timeout helpers."""

from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone

from .models import UserSession


def client_ip(request) -> str:
    if request is None:
        return ""
    forwarded = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    return (forwarded or request.META.get("REMOTE_ADDR") or "")[:64]


def describe_user_agent(user_agent: str) -> str:
    text = user_agent or ""
    if not text:
        return "Unknown device"
    browser = ""
    if "Edg/" in text or "Edg " in text:
        browser = "Edge"
    elif "Firefox/" in text:
        browser = "Firefox"
    elif "Chrome/" in text or "CriOS/" in text:
        browser = "Chrome"
    elif "Safari/" in text:
        browser = "Safari"
    system = ""
    if "Windows" in text:
        system = "Windows"
    elif "Android" in text:
        system = "Android"
    elif "iPhone" in text or "iPad" in text:
        system = "iOS"
    elif "Mac OS X" in text or "Macintosh" in text:
        system = "macOS"
    elif "Linux" in text:
        system = "Linux"
    if browser and system:
        return f"{browser} on {system}"
    return browser or system or text[:80]


def record_login_session(request, user) -> UserSession | None:
    if request is None:
        return None
    session = getattr(request, "session", None)
    session_key = getattr(session, "session_key", None)
    if not session_key:
        return None
    now = timezone.now()
    tracked, _ = UserSession.objects.update_or_create(
        session_key=session_key,
        defaults={
            "user": user,
            "user_agent": (request.META.get("HTTP_USER_AGENT") or "")[:1000],
            "ip_address": client_ip(request),
            "last_seen_at": now,
            "revoked_at": None,
            "revoked_reason": "",
        },
    )
    from apps.events import notify

    notify(f"sessions:{user.pk}")
    return tracked


def idle_timeout() -> timedelta | None:
    minutes = int(getattr(settings, "SESSION_IDLE_TIMEOUT_MINUTES", 30) or 0)
    if minutes <= 0:
        return None
    return timedelta(minutes=minutes)


def revoke_session_record(tracked: UserSession, reason: str, now=None) -> None:
    now = now or timezone.now()
    tracked.revoked_at = now
    tracked.revoked_reason = reason
    tracked.save(update_fields=["revoked_at", "revoked_reason"])
    Session.objects.filter(session_key=tracked.session_key).delete()
    from apps.events import notify

    notify(f"sessions:{tracked.user_id}")


def list_active_sessions(user, now=None) -> list[UserSession]:
    """Return the user's active sessions and retire idle or expired rows."""
    now = now or timezone.now()
    timeout = idle_timeout()
    cutoff = now - timeout if timeout else None
    sessions = list(UserSession.objects.filter(user=user, revoked_at__isnull=True))
    if not sessions:
        return []
    live_keys = set(
        Session.objects.filter(
            session_key__in=[item.session_key for item in sessions],
            expire_date__gt=now,
        ).values_list("session_key", flat=True)
    )
    active = []
    for item in sessions:
        if cutoff is not None and item.last_seen_at <= cutoff:
            revoke_session_record(item, UserSession.RevokeReason.IDLE, now)
        elif item.session_key not in live_keys:
            revoke_session_record(item, UserSession.RevokeReason.EXPIRED, now)
        else:
            active.append(item)
    active.sort(key=lambda item: item.last_seen_at, reverse=True)
    return active


def revoke_other_sessions(user, current_session_key: str | None) -> int:
    now = timezone.now()
    queryset = UserSession.objects.filter(user=user, revoked_at__isnull=True)
    if current_session_key:
        queryset = queryset.exclude(session_key=current_session_key)
    records = list(queryset)
    for item in records:
        revoke_session_record(item, UserSession.RevokeReason.USER, now)
    return len(records)
