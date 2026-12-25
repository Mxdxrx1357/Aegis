from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash

from .serializers import (
    EmailVerifySerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    SignupSerializer,
    TwoFactorCodeSerializer,
    TwoFactorDisableSerializer,
    TwoFactorLoginSerializer,
    UserSerializer,
    UserSessionSerializer,
)
from .sessions import (
    list_active_sessions,
    revoke_other_sessions,
    revoke_session_record,
)
from .services import (
    build_sso_authorize_url,
    change_password,
    confirm_password_reset,
    discover_workspace_sso,
    create_two_factor_challenge,
    disable_two_factor,
    enable_two_factor,
    login_with_google,
    login_with_oidc,
    register_user,
    request_email_verification,
    request_password_reset,
    setup_two_factor,
    verify_email_address,
    verify_two_factor_login,
)
from .throttles import (
    LoginEmailThrottle,
    LoginIPThrottle,
    PasswordResetThrottle,
    SignupThrottle,
)


def _as_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


class SignupView(APIView):
    """Create an account and sign the user in."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [SignupThrottle]

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = register_user(
                email=data["email"],
                password=data["password"],
                full_name=data.get("full_name", ""),
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        login(request, user)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """Start a session with email and password."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginIPThrottle, LoginEmailThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        password = serializer.validated_data["password"]

        user = authenticate(request, username=email, password=password)
        if user is None:
            # Same answer for unknown email, wrong password and inactive user.
            return Response(
                {
                    "detail": "Invalid email or password.",
                    "code": "invalid_credentials",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if getattr(settings, "REQUIRE_EMAIL_VERIFICATION", False) and not user.email_verified:
            return Response(
                {
                    "detail": "Verify your email address before signing in.",
                    "code": "email_not_verified",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if user.two_factor_enabled:
            return Response(
                {
                    "two_factor_required": True,
                    "challenge": create_two_factor_challenge(user),
                }
            )
        login(request, user)
        return Response(UserSerializer(user).data)


class TwoFactorLoginView(APIView):
    """Complete a login with a TOTP code or recovery code."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginIPThrottle]

    def post(self, request):
        serializer = TwoFactorLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = verify_two_factor_login(
                challenge=serializer.validated_data["challenge"],
                code=serializer.validated_data["code"],
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        login(request, user)
        return Response(UserSerializer(user).data)


class EmailVerifyView(APIView):
    """Verify an email address from the emailed token."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = EmailVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = verify_email_address(token=serializer.validated_data["token"])
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response({"detail": "Email address verified.", "email_verified": user.email_verified})


class EmailVerificationResendView(APIView):
    """Send a new verification email to the signed-in user."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            request_email_verification(request.user)
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        except Exception as exc:  # noqa: BLE001 - return a clear mail failure.
            return Response(
                {"detail": f"Could not send verification email: {exc}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"detail": "Verification email sent."})


class TwoFactorSetupView(APIView):
    """Start two-factor setup and return the shared secret."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            data = setup_two_factor(request.user)
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response(data)


class TwoFactorEnableView(APIView):
    """Confirm a TOTP code and enable two-factor login."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = TwoFactorCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            recovery_codes = enable_two_factor(
                request.user, code=serializer.validated_data["code"]
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response(
            {"two_factor_enabled": True, "recovery_codes": recovery_codes}
        )


class TwoFactorDisableView(APIView):
    """Disable two-factor login after checking the password."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = TwoFactorDisableSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            disable_two_factor(
                request.user, password=serializer.validated_data["password"]
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response({"two_factor_enabled": False})


class GoogleSSOLoginView(APIView):
    """Sign in with a verified Google ID token."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request):
        id_token = request.data.get("id_token")
        workspace_id = request.data.get("workspace_id")
        workspace_slug = request.data.get("workspace_slug")
        try:
            user = login_with_google(
                id_token=id_token,
                workspace_id=workspace_id,
                workspace_slug=workspace_slug,
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        login(request, user)
        return Response(UserSerializer(user).data)


class OIDCSSOLoginView(APIView):
    """Sign in with a Microsoft or generic OpenID Connect token or code."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    provider = "oidc"

    def post(self, request):
        try:
            user = login_with_oidc(
                provider=self.provider,
                id_token=request.data.get("id_token"),
                code=request.data.get("code"),
                redirect_uri=request.data.get("redirect_uri"),
                workspace_id=request.data.get("workspace_id"),
                workspace_slug=request.data.get("workspace_slug"),
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        login(request, user)
        return Response(UserSerializer(user).data)


class MicrosoftSSOLoginView(OIDCSSOLoginView):
    provider = "microsoft"


class SSODiscoverView(APIView):
    """Return workspace SSO providers that match an email domain."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        email = request.query_params.get("email")
        domain = request.query_params.get("domain")
        if not email and not domain:
            raise DRFValidationError(
                {"email": "Provide an email address or domain."}
            )
        try:
            payload = discover_workspace_sso(email=email, domain=domain)
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response(payload)


class SSOAuthorizeView(APIView):
    """Return the identity provider authorization URL for workspace SSO."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        from apps.workspaces.models import Workspace

        workspace_slug = request.query_params.get("workspace_slug") or ""
        workspace = Workspace.objects.filter(slug=workspace_slug).first()
        if workspace is None:
            raise DRFValidationError({"workspace": "Workspace was not found."})
        try:
            payload = build_sso_authorize_url(
                workspace=workspace,
                redirect_uri=request.query_params.get("redirect_uri") or "",
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response(payload)


class SSOCallbackView(APIView):
    """Complete an authorization-code SSO login from a signed state."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request):
        from django.core import signing

        state = request.data.get("state") or ""
        code = request.data.get("code") or ""
        if not code:
            raise DRFValidationError({"code": "Authorization code is required."})
        try:
            state_data = signing.loads(state, salt="aegis-sso", max_age=600)
        except Exception as exc:  # noqa: BLE001
            raise DRFValidationError(
                {"state": "SSO state is invalid or expired. Start sign-in again."}
            ) from exc
        try:
            user = login_with_oidc(
                provider=state_data["provider"],
                code=code,
                redirect_uri=state_data["redirect_uri"],
                workspace_id=state_data["workspace_id"],
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        login(request, user)
        return Response(UserSerializer(user).data)


class LogoutView(APIView):
    """End the current session."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .models import UserSession

        current_key = getattr(getattr(request, "session", None), "session_key", None)
        if current_key:
            tracked = UserSession.objects.filter(
                user=request.user, session_key=current_key
            ).first()
            if tracked is not None:
                revoke_session_record(tracked, UserSession.RevokeReason.LOGOUT)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """Return the signed-in user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class PasswordChangeView(APIView):
    """Change the signed-in user's password and keep the session."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = change_password(
                user=request.user,
                current_password=serializer.validated_data["current_password"],
                new_password=serializer.validated_data["new_password"],
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        update_session_auth_hash(request, user)
        return Response({"detail": "Password changed."})


class PasswordResetRequestView(APIView):
    """Send a password reset link when the email belongs to an active user."""

    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request_password_reset(email=serializer.validated_data["email"])
        return Response(
            {
                "detail": (
                    "If an account exists for this email, a reset link has been sent."
                )
            }
        )


class PasswordResetConfirmView(APIView):
    """Set a new password from a reset link token."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            confirm_password_reset(
                uid=data["uid"],
                token=data["token"],
                new_password=data["new_password"],
            )
        except DjangoValidationError as exc:
            raise _as_drf_error(exc) from exc
        return Response(
            {"detail": "Password has been reset. Sign in with your new password."}
        )


class SessionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sessions = list_active_sessions(request.user)
        serializer = UserSessionSerializer(sessions, many=True, context={"request": request})
        return Response(serializer.data)


class SessionRevokeView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, session_id):
        from .models import UserSession

        tracked = UserSession.objects.filter(user=request.user, pk=session_id).first()
        if tracked is None:
            raise NotFound("Session not found.")
        is_current = (
            getattr(request, "session", None) is not None
            and request.session.session_key == tracked.session_key
        )
        revoke_session_record(tracked, UserSession.RevokeReason.USER)
        if is_current:
            logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionRevokeOthersView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        current_key = getattr(getattr(request, "session", None), "session_key", None)
        count = revoke_other_sessions(request.user, current_key)
        return Response({"revoked": count})

from django.http import StreamingHttpResponse

from .stream import session_stream_events


class SessionStreamView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        max_events = 0
        try:
            max_events = int(request.query_params.get("max_events", "0"))
        except (TypeError, ValueError):
            max_events = 0
        max_events = max(0, min(max_events, 100))
        response = StreamingHttpResponse(
            session_stream_events(request.user, max_events=max_events),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
