"""Middleware that enforces API token scopes and workspace scope."""

import re
import time

from django.core.cache import cache
from django.http import JsonResponse

from .services import resolve_api_token

_WORKSPACE_PATH = re.compile(r"^/api/v1/workspaces/([0-9a-fA-F-]{32,36})/")
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _count_token_error(token) -> None:
    if token is None:
        return
    from django.db.models import F

    from .models import ApiToken

    ApiToken.objects.filter(pk=token.pk).update(error_count=F("error_count") + 1)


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
                _count_token_error(token)
                return JsonResponse(
                    {"detail": detail, "code": "token_scope_required"},
                    status=403,
                )
            match = _WORKSPACE_PATH.match(request.path)
            if match and match.group(1).lower() != str(token.workspace_id).lower():
                _count_token_error(token)
                return JsonResponse(
                    {"detail": "Workspace not found."},
                    status=404,
                )
            # Per-token rate limiting (requests per minute).
            from django.conf import settings

            if token.rate_limit_per_minute is not None:
                limit = int(token.rate_limit_per_minute)
            else:
                limit = int(getattr(settings, "API_TOKEN_RATE_LIMIT_PER_MINUTE", 60) or 0)
            if limit > 0:
                minute_bucket = int(time.time() // 60)
                cache_key = f"ratelimit:api_token:{token.id}:{minute_bucket}"
                try:
                    if not cache.add(cache_key, 0, timeout=120):
                        pass
                    try:
                        current = cache.incr(cache_key)
                    except ValueError:
                        cache.set(cache_key, 1, timeout=120)
                        current = 1
                    if current > limit:
                        _count_token_error(token)
                        return JsonResponse(
                            {"detail": "Rate limit exceeded.", "code": "rate_limited"},
                            status=429,
                        )
                except Exception:  # noqa: BLE001
                    pass
        response = self.get_response(request)
        if response.status_code >= 400:
            _count_token_error(getattr(request, "_resolved_api_token", None))
        return response
