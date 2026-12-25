"""Small project-level views that do not belong to a Django app."""

from pathlib import Path

from django.conf import settings
from django.db import connection
import os

from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.http import require_safe


@require_safe
def healthz(request):
    """Return JSON health status. Checks the database with a simple query."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001 - report any database failure as unhealthy.
        return JsonResponse(
            {"status": "error", "database": "unavailable"}, status=503
        )
    return JsonResponse({"status": "ok", "database": "ok"})


@require_safe
def readyz(request):
    """Readiness check: database and Redis must both be reachable."""
    status = {"status": "ok", "database": "ok", "redis": "ok"}
    http_status = 200
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001
        status["database"] = "unavailable"
        status["status"] = "error"
        http_status = 503
    try:
        import redis

        url = os.environ.get("EVENTS_REDIS_URL") or os.environ.get(
            "CELERY_BROKER_URL", "redis://127.0.0.1:6379/0"
        )
        client = redis.from_url(url, socket_connect_timeout=1)
        client.ping()
        client.close()
    except Exception:  # noqa: BLE001
        status["redis"] = "unavailable"
        status["status"] = "error"
        http_status = 503
    return JsonResponse(status, status=http_status)


@require_safe
def serve_frontend(request, path=""):
    """Serve the statically exported desktop frontend, with SPA fallback."""
    root = Path(settings.FRONTEND_DIR).resolve()
    if path:
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise Http404
        if target.is_file():
            return FileResponse(target.open("rb"))
    index = root / "index.html"
    if index.is_file():
        return FileResponse(index.open("rb"))
    raise Http404
