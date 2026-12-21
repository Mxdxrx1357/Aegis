"""Middleware that enforces read-only workspace scope for API tokens."""

import re

from django.http import JsonResponse

from .services import resolve_api_token

_WORKSPACE_PATH = re.compile(r"^/api/v1/workspaces/([0-9a-fA-F-]{32,36})/")


class ApiTokenScopeMiddleware:
    """Reject unsafe or cross-workspace requests made with a bearer token."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if header.startswith("Bearer "):
            raw = header[len("Bearer ") :].strip()
            token = resolve_api_token(raw)
            if token is None:
                return JsonResponse(
                    {"detail": "Invalid or revoked API token.", "code": "invalid_token"},
                    status=401,
                )
            request._resolved_api_token = token
            request.api_token = token
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                return JsonResponse(
                    {
                        "detail": "API tokens are read-only. Use a signed-in session for changes.",
                        "code": "token_read_only",
                    },
                    status=403,
                )
            match = _WORKSPACE_PATH.match(request.path)
            if match and match.group(1).lower() != str(token.workspace_id).lower():
                return JsonResponse(
                    {"detail": "Workspace not found."},
                    status=404,
                )
        return self.get_response(request)
