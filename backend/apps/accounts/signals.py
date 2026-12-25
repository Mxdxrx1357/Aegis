"""Active session tracking hooks for Django authentication."""

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from .models import UserSession
from .sessions import record_login_session, revoke_session_record


@receiver(user_logged_in)
def track_login_session(sender, request, user, **kwargs):
    record_login_session(request, user)


@receiver(user_logged_out)
def track_logout_session(sender, request, user, **kwargs):
    if request is None or user is None:
        return
    session = getattr(request, "session", None)
    session_key = getattr(session, "session_key", None)
    if not session_key:
        return
    try:
        tracked = UserSession.objects.get(session_key=session_key, user=user)
    except UserSession.DoesNotExist:
        return
    revoke_session_record(tracked, UserSession.RevokeReason.USER)
