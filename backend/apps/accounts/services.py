"""Authentication business rules."""

import hashlib
import json
import logging
import secrets
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import EmailVerificationToken, TwoFactorChallenge, User
from .totp import (
    generate_secret,
    hash_recovery_code,
    new_recovery_codes,
    provisioning_uri,
    verify_totp,
)

logger = logging.getLogger(__name__)
EMAIL_TAKEN_MESSAGE = "An account with this email already exists."


def verify_google_id_token(id_token: str) -> dict:
    """Verify a Google ID token and return its claims."""
    id_token = (id_token or "").strip()
    if not id_token:
        raise ValidationError({"id_token": "ID token is required."})
    url = f"https://oauth2.googleapis.com/tokeninfo?id_token={id_token}"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            claims = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError({"id_token": "Google ID token is invalid."}) from exc
    if claims.get("email_verified") not in (True, "true"):
        raise ValidationError({"id_token": "Google email is not verified."})
    if not claims.get("email"):
        raise ValidationError({"id_token": "Google token has no email."})
    return claims


def login_with_google(
    *,
    id_token: str,
    workspace_id=None,
    workspace_slug: str | None = None,
):
    """Verify a Google ID token against one configured workspace."""
    claims = verify_google_id_token(id_token)
    email = claims["email"].strip().lower()
    audience = claims.get("aud")
    domain = email.split("@")[-1]

    from apps.workspaces.models import Workspace, WorkspaceSSOSettings

    if workspace_id is not None:
        workspace = Workspace.objects.filter(pk=workspace_id).first()
    else:
        workspace = Workspace.objects.filter(slug=workspace_slug).first() if workspace_slug else None
    if workspace is None:
        raise ValidationError({"workspace": "Workspace is required for SSO."})
    sso = WorkspaceSSOSettings.objects.filter(workspace=workspace).first()
    if sso is None or sso.provider != "google":
        raise ValidationError({"workspace": "Google SSO is not configured for this workspace."})
    if (sso.domain or "").strip().lower() != domain:
        raise ValidationError({"email": "Email domain is not allowed for this workspace."})
    if not sso.client_id or audience != sso.client_id:
        raise ValidationError({"id_token": "Google token audience does not match."})

    full_name = claims.get("name", "")
    user = User.objects.filter(email=email).first()
    if user is None:
        user = User.objects.create_user(
            email=email,
            password=secrets.token_urlsafe(32),
            full_name=full_name,
        )
    if not user.email_verified:
        user.email_verified = True
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified", "email_verified_at", "updated_at"])

    from apps.workspaces.models import Membership

    if not Membership.objects.filter(workspace=workspace, user=user).exists():
        Membership.objects.create(workspace=workspace, user=user, role=Membership.Role.MEMBER)
    return user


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
            user = User.objects.create_user(
                email=email,
                password=password,
                full_name=candidate.full_name,
            )
    except IntegrityError as exc:
        # Another request created the same email at the same time.
        raise ValidationError({"email": EMAIL_TAKEN_MESSAGE}) from exc
    try:
        request_email_verification(user)
    except Exception:  # noqa: BLE001 - email outage must not fail signup.
        logger.exception("Could not send verification email for user %s", user.pk)
    return user


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def request_email_verification(user: User) -> str:
    """Create a single-use verification token and email the link."""
    if user.email_verified:
        raise ValidationError({"email": "This email address is already verified."})
    raw = secrets.token_urlsafe(32)
    EmailVerificationToken.objects.create(
        user=user,
        token_hash=_hash_token(raw),
        expires_at=timezone.now() + timedelta(hours=24),
    )
    verify_url = f"{settings.FRONTEND_URL}/verify-email?token={raw}"
    send_mail(
        "Verify your Aegis email address",
        (
            "Use this link to verify your email address for Aegis:\n\n"
            f"{verify_url}\n\n"
            "The link expires in 24 hours. If you did not sign up, ignore this email."
        ),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )
    return raw


def verify_email_address(*, token: str) -> User:
    digest = _hash_token((token or "").strip())
    row = (
        EmailVerificationToken.objects.select_related("user")
        .filter(token_hash=digest, used_at__isnull=True)
        .first()
    )
    if row is None or row.expires_at <= timezone.now():
        raise ValidationError(
            {"token": "This verification link is invalid or has expired."}
        )
    now = timezone.now()
    with transaction.atomic():
        row.used_at = now
        row.save(update_fields=["used_at"])
        user = row.user
        user.email_verified = True
        user.email_verified_at = now
        user.save(update_fields=["email_verified", "email_verified_at", "updated_at"])
    return user


def setup_two_factor(user: User) -> dict:
    if user.two_factor_enabled:
        raise ValidationError({"two_factor": "Two-factor login is already enabled."})
    secret = generate_secret()
    user.two_factor_secret = secret
    user.save(update_fields=["two_factor_secret", "updated_at"])
    return {
        "secret": secret,
        "otpauth_uri": provisioning_uri(email=user.email, secret=secret),
    }


def enable_two_factor(user: User, *, code: str) -> list[str]:
    if user.two_factor_enabled:
        raise ValidationError({"two_factor": "Two-factor login is already enabled."})
    if not user.two_factor_secret or not verify_totp(user.two_factor_secret, code):
        raise ValidationError({"code": "The authentication code is not valid."})
    recovery_codes = new_recovery_codes()
    user.two_factor_enabled = True
    user.two_factor_recovery_codes = [hash_recovery_code(item) for item in recovery_codes]
    user.save(
        update_fields=[
            "two_factor_enabled",
            "two_factor_recovery_codes",
            "updated_at",
        ]
    )
    return recovery_codes


def disable_two_factor(user: User, *, password: str) -> None:
    if not user.two_factor_enabled:
        raise ValidationError({"two_factor": "Two-factor login is not enabled."})
    if not user.check_password(password or ""):
        raise ValidationError({"password": "Password is not correct."})
    user.two_factor_enabled = False
    user.two_factor_secret = ""
    user.two_factor_recovery_codes = []
    user.save(
        update_fields=[
            "two_factor_enabled",
            "two_factor_secret",
            "two_factor_recovery_codes",
            "updated_at",
        ]
    )


def create_two_factor_challenge(user: User) -> str:
    raw = secrets.token_urlsafe(32)
    TwoFactorChallenge.objects.create(
        user=user,
        token_hash=_hash_token(raw),
        expires_at=timezone.now() + timedelta(minutes=5),
    )
    return raw


def verify_two_factor_login(*, challenge: str, code: str) -> User:
    digest = _hash_token((challenge or "").strip())
    row = (
        TwoFactorChallenge.objects.select_related("user")
        .filter(token_hash=digest, used_at__isnull=True)
        .first()
    )
    if row is None or row.expires_at <= timezone.now():
        raise ValidationError({"challenge": "The login challenge is invalid or has expired."})
    user = row.user
    if not user.is_active or not user.two_factor_enabled:
        raise ValidationError({"challenge": "The login challenge is not valid."})
    code = (code or "").strip()
    valid = verify_totp(user.two_factor_secret, code)
    if not valid:
        digest_code = hash_recovery_code(code)
        codes = list(user.two_factor_recovery_codes or [])
        if digest_code in codes:
            codes.remove(digest_code)
            user.two_factor_recovery_codes = codes
            user.save(update_fields=["two_factor_recovery_codes", "updated_at"])
            valid = True
    if not valid:
        raise ValidationError({"code": "The authentication code is not valid."})
    now = timezone.now()
    row.used_at = now
    row.save(update_fields=["used_at"])
    TwoFactorChallenge.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    return user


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
