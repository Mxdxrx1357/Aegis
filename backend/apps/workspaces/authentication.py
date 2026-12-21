"""Bearer token authentication for read-only workspace API tokens."""

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .services import resolve_api_token


class ApiTokenAuthentication(BaseAuthentication):
    """Accept ``Authorization: Bearer <token>`` and return the token owner."""

    keyword = "Bearer"

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.startswith(f"{self.keyword} "):
            return None
        raw = header[len(self.keyword) + 1 :].strip()
        http_request = getattr(request, "_request", request)
        cached = getattr(http_request, "_resolved_api_token", None)
        token = cached if cached is not None else resolve_api_token(raw)
        if token is None:
            raise AuthenticationFailed("Invalid or revoked API token.")
        return (token.created_by, token)

    def authenticate_header(self, request):
        # Return None so missing credentials give 403 (the project convention)
        # instead of 401. Invalid bearer tokens are rejected by the middleware.
        return None
