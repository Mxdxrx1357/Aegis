"""Authentication business rules."""

import base64
import hashlib
import json
import logging
import secrets
import urllib.parse
import urllib.request
from datetime import timedelta

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.core import signing

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.workspaces.secrets import decrypt_secret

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


def _provision_sso_user(workspace, *, email: str, full_name: str = "") -> User:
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


def _b64url_decode(part: str) -> bytes:
    padded = part + "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _sso_json(url: str, *, form: dict | None = None) -> dict:
    try:
        if form is None:
            request = urllib.request.Request(url)
        else:
            request = urllib.request.Request(
                url,
                data=urllib.parse.urlencode(form).encode("utf-8"),
                method="POST",
            )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(
            {"id_token": "Could not read the identity provider configuration."}
        ) from exc


def _sso_issuer_url(sso) -> str:
    if sso.provider == "microsoft":
        tenant = (sso.tenant_id or "common").strip() or "common"
        return f"https://login.microsoftonline.com/{tenant}/v2.0"
    issuer = (sso.issuer or "").strip().rstrip("/")
    if not issuer.startswith(("https://", "http://")):
        raise ValidationError(
            {"issuer": "Configure an HTTPS issuer URL for OpenID Connect."}
        )
    return issuer


def _fetch_oidc_discovery(issuer_url: str) -> dict:
    discovery = _sso_json(issuer_url.rstrip("/") + "/.well-known/openid-configuration")
    if not discovery.get("jwks_uri") or not discovery.get("issuer"):
        raise ValidationError(
            {"issuer": "The identity provider discovery document is incomplete."}
        )
    return discovery


def _verify_oidc_id_token(
    id_token: str,
    *,
    discovery: dict,
    client_id: str,
) -> dict:
    token = (id_token or "").strip()
    if not token:
        raise ValidationError({"id_token": "ID token is required."})
    parts = token.split(".")
    if len(parts) != 3:
        raise ValidationError({"id_token": "ID token is invalid."})
    try:
        header = json.loads(_b64url_decode(parts[0]))
        claims = json.loads(_b64url_decode(parts[1]))
        signature = _b64url_decode(parts[2])
    except Exception as exc:  # noqa: BLE001
        raise ValidationError({"id_token": "ID token is invalid."}) from exc
    algorithms = {
        "RS256": hashes.SHA256(),
        "RS384": hashes.SHA384(),
        "RS512": hashes.SHA512(),
    }
    algorithm = header.get("alg")
    if algorithm not in algorithms:
        raise ValidationError({"id_token": "ID token algorithm is not supported."})
    jwks = _sso_json(discovery["jwks_uri"])
    kid = header.get("kid")
    key_data = None
    for key in jwks.get("keys", []):
        if key.get("kty") == "RSA" and (kid is None or key.get("kid") == kid):
            key_data = key
            break
    if key_data is None:
        raise ValidationError({"id_token": "ID token signing key was not found."})
    try:
        n = int.from_bytes(_b64url_decode(key_data["n"]), "big")
        e = int.from_bytes(_b64url_decode(key_data["e"]), "big")
        public_key = rsa.RSAPublicNumbers(e, n).public_key()
        public_key.verify(
            signature,
            f"{parts[0]}.{parts[1]}".encode("ascii"),
            padding.PKCS1v15(),
            algorithms[algorithm],
        )
    except Exception as exc:  # noqa: BLE001
        raise ValidationError({"id_token": "ID token signature is invalid."}) from exc

    now = timezone.now().timestamp()
    expires_at = claims.get("exp")
    if not isinstance(expires_at, (int, float)) or expires_at <= now - 60:
        raise ValidationError({"id_token": "ID token has expired."})
    not_before = claims.get("nbf")
    if isinstance(not_before, (int, float)) and not_before > now + 60:
        raise ValidationError({"id_token": "ID token is not valid yet."})
    issuer_claim = str(claims.get("iss") or "").rstrip("/")
    expected_issuer = str(discovery.get("issuer") or "").rstrip("/")
    if "{tenantid}" in expected_issuer:
        tenant_id = str(claims.get("tid") or "")
        if not tenant_id or issuer_claim != expected_issuer.replace("{tenantid}", tenant_id):
            raise ValidationError({"id_token": "ID token issuer does not match."})
    elif not issuer_claim or issuer_claim != expected_issuer:
        raise ValidationError({"id_token": "ID token issuer does not match."})
    audience = claims.get("aud")
    if isinstance(audience, (list, tuple)):
        audience_ok = client_id in audience
    else:
        audience_ok = audience == client_id
    if not client_id or not audience_ok:
        raise ValidationError({"id_token": "ID token audience does not match."})
    return claims


def _exchange_oidc_code(
    discovery: dict,
    *,
    code: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
) -> str:
    token_endpoint = discovery.get("token_endpoint")
    if not token_endpoint:
        raise ValidationError(
            {"code": "The identity provider has no token endpoint."}
        )
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
    }
    if client_secret:
        form["client_secret"] = client_secret
    response = _sso_json(token_endpoint, form=form)
    id_token = response.get("id_token")
    if not id_token:
        raise ValidationError({"id_token": "The token response has no ID token."})
    return id_token


def login_with_oidc(
    *,
    provider: str,
    id_token: str | None = None,
    code: str | None = None,
    redirect_uri: str | None = None,
    workspace_id=None,
    workspace_slug: str | None = None,
):
    """Sign in through Microsoft Entra ID or a generic OpenID Connect provider."""
    from apps.workspaces.models import Workspace, WorkspaceSSOSettings

    if workspace_id is not None:
        workspace = Workspace.objects.filter(pk=workspace_id).first()
    else:
        workspace = Workspace.objects.filter(slug=workspace_slug).first() if workspace_slug else None
    if workspace is None:
        raise ValidationError({"workspace": "Workspace is required for SSO."})
    sso = WorkspaceSSOSettings.objects.filter(workspace=workspace).first()
    allowed = {"oidc", "okta"} if provider == "oidc" else {provider}
    if sso is None or sso.provider not in allowed:
        label = "Microsoft" if provider == "microsoft" else "OpenID Connect"
        raise ValidationError(
            {"workspace": f"{label} SSO is not configured for this workspace."}
        )
    if not sso.client_id:
        raise ValidationError({"workspace": "SSO client ID is not configured."})
    if not (sso.domain or "").strip():
        raise ValidationError({"workspace": "SSO email domain is not configured."})
    discovery = _fetch_oidc_discovery(_sso_issuer_url(sso))
    token = (id_token or "").strip()
    if not token:
        if not (code or "").strip():
            raise ValidationError(
                {"id_token": "Provide an ID token or an authorization code."}
            )
        if not redirect_uri:
            raise ValidationError(
                {"redirect_uri": "Redirect URI is required for code exchange."}
            )
        token = _exchange_oidc_code(
            discovery,
            code=code.strip(),
            redirect_uri=redirect_uri,
            client_id=sso.client_id,
            client_secret=decrypt_secret(sso.client_secret),
        )
    claims = _verify_oidc_id_token(
        token, discovery=discovery, client_id=sso.client_id
    )
    if claims.get("email_verified") in (False, "false"):
        raise ValidationError({"email": "Email is not verified by the identity provider."})
    email = str(
        claims.get("email")
        or claims.get("preferred_username")
        or claims.get("upn")
        or ""
    ).strip().lower()
    if "@" not in email:
        raise ValidationError({"email": "The identity provider did not return an email address."})
    domain = email.split("@")[-1]
    if domain != (sso.domain or "").strip().lower():
        raise ValidationError({"email": "Email domain is not allowed for this workspace."})
    full_name = str(claims.get("name") or "").strip()
    return _provision_sso_user(workspace, email=email, full_name=full_name)


def build_sso_authorize_url(*, workspace, redirect_uri: str, provider: str | None = None) -> dict:
    """Build the provider authorization URL and signed state for a redirect flow."""
    from apps.workspaces.models import WorkspaceSSOSettings

    sso = WorkspaceSSOSettings.objects.filter(workspace=workspace).first()
    if sso is None:
        raise ValidationError({"workspace": "SSO is not configured for this workspace."})
    provider = (provider or sso.provider or "").strip().lower()
    if provider not in {"microsoft", "oidc", "okta"}:
        raise ValidationError(
            {"provider": "Redirect SSO is available for Microsoft and OpenID Connect."}
        )
    if not redirect_uri or not redirect_uri.startswith(("https://", "http://")):
        raise ValidationError({"redirect_uri": "A valid redirect URI is required."})
    if not sso.client_id:
        raise ValidationError({"workspace": "SSO client ID is not configured."})
    discovery = _fetch_oidc_discovery(_sso_issuer_url(sso))
    authorize_endpoint = discovery.get("authorization_endpoint")
    if not authorize_endpoint:
        raise ValidationError(
            {"issuer": "The identity provider has no authorization endpoint."}
        )
    state = signing.dumps(
        {
            "workspace_id": str(workspace.id),
            "provider": provider,
            "redirect_uri": redirect_uri,
        },
        salt="aegis-sso",
        compress=True,
    )
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": sso.client_id,
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": "openid email profile",
            "state": state,
            "nonce": secrets.token_urlsafe(16),
        }
    )
    separator = "&" if "?" in authorize_endpoint else "?"
    return {
        "authorize_url": f"{authorize_endpoint}{separator}{query}",
        "state": state,
    }


def discover_workspace_sso(*, email: str | None = None, domain: str | None = None) -> dict:
    """Find active workspace SSO providers for an email domain."""
    from apps.workspaces.models import WorkspaceSSOSettings

    raw_email = (email or "").strip().lower()
    if raw_email:
        if "@" not in raw_email:
            raise ValidationError(
                {"email": "Enter an email address with a domain."}
            )
        domain_value = raw_email.rsplit("@", 1)[-1].strip(".")
    else:
        domain_value = (domain or "").strip().lower()
        if domain_value.startswith("@"):
            domain_value = domain_value[1:]
        domain_value = domain_value.strip(".")
    if not domain_value or "." not in domain_value:
        raise ValidationError({"email": "Enter a valid email address or domain."})
    rows = (
        WorkspaceSSOSettings.objects.select_related("workspace")
        .filter(domain__iexact=domain_value, workspace__is_active=True)
        .exclude(provider=WorkspaceSSOSettings.Provider.NONE)
        .order_by("workspace__name")
    )
    matches = []
    for row in rows:
        matches.append(
            {
                "workspace_id": str(row.workspace_id),
                "workspace_name": row.workspace.name,
                "workspace_slug": row.workspace.slug,
                "provider": row.provider,
                # Google client IDs are public OAuth identifiers.
                "client_id": row.client_id if row.provider == "google" else "",
            }
        )
    return {"domain": domain_value, "matches": matches}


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


def change_password(*, user: User, current_password: str, new_password: str) -> User:
    """Change the password of a signed-in user after checking the old one."""
    if not user.check_password(current_password or ""):
        raise ValidationError({"current_password": "Current password is not correct."})
    try:
        validate_password(new_password, user=user)
    except ValidationError as exc:
        raise ValidationError({"new_password": list(exc.messages)}) from exc
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    return user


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
