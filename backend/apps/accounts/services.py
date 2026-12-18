"""Authentication business rules."""

import logging

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import User

logger = logging.getLogger(__name__)
EMAIL_TAKEN_MESSAGE = "An account with this email already exists."


def register_user(*, email: str, password: str, full_name: str = "") -> User:
    """Create a new active user account.

    The email is stored in lowercase. Raises ``ValidationError`` with a
    ``message_dict`` when the email is already in use or the password fails
    Django's password validators.
    """
    email = (email or "").strip().lower()
    if not email:
        raise ValidationError({"email": "Email is required."})
    if User.objects.filter(email=email).exists():
        raise ValidationError({"email": EMAIL_TAKEN_MESSAGE})

    candidate = User(email=email, full_name=(full_name or "").strip())
    try:
        validate_password(password, user=candidate)
    except ValidationError as exc:
        raise ValidationError({"password": list(exc.messages)}) from exc

    try:
        with transaction.atomic():
            return User.objects.create_user(
                email=email,
                password=password,
                full_name=candidate.full_name,
            )
    except IntegrityError as exc:
        # Another request created the same email at the same time.
        raise ValidationError({"email": EMAIL_TAKEN_MESSAGE}) from exc


def request_password_reset(*, email: str) -> bool:
    """Email a reset link when an active user has ``email``.

    Always returns without raising for unknown emails so the endpoint does not
    reveal which addresses have accounts. Returns True when a message was sent.
    """
    email = (email or "").strip().lower()
    if not email:
        return False
    user = User.objects.filter(email=email, is_active=True).first()
    if user is None:
        return False
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    reset_url = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
    try:
        send_mail(
            "Reset your Aegis password",
            (
                "Use this link to set a new password for Aegis:\n\n"
                f"{reset_url}\n\n"
                "If you did not ask for this, ignore this email."
            ),
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - email outage must not reveal account state.
        logger.exception("Could not send password reset email for user %s", user.pk)
        return False
    return True


def confirm_password_reset(*, uid: str, token: str, new_password: str) -> User:
    """Set a new password when the reset token is valid."""
    try:
        user_id = force_str(urlsafe_base64_decode(uid or ""))
        user = User.objects.get(pk=user_id, is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        raise ValidationError(
            {"token": "This password reset link is invalid or has expired."}
        ) from None
    if not default_token_generator.check_token(user, token or ""):
        raise ValidationError(
            {"token": "This password reset link is invalid or has expired."}
        )
    try:
        validate_password(new_password, user=user)
    except ValidationError as exc:
        raise ValidationError({"new_password": list(exc.messages)}) from exc
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    return user
