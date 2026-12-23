"""Middleware that enforces API token scopes and workspace scope."""

import re

from django.http import JsonResponse

from .services import resolve_api_token

_WORKSPACE_PATH = re.compile(r"^/api/v1/workspaces/([0-9a-fA-F-]{32,36})/")
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class ApiTokenScopeMiddleware:
    """Reject requests outside the token's workspace or missing a scope."""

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
            required = "read" if request.method in _SAFE_METHODS else "write"
            if required not in token.scopes:
                detail = (
                    "This API token can read only."
                    if required == "read"
                    else "This API token cannot change data."
                )
                return JsonResponse(
                    {"detail": detail, "code": "token_scope_required"},
                    status=403,
                )
            match = _WORKSPACE_PATH.match(request.path)
            if match and match.group(1).lower() != str(token.workspace_id).lower():
                return JsonResponse(
                    {"detail": "Workspace not found."},
                    status=404,
                )
        return self.get_response(request)
