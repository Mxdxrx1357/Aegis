"""Dedicated sandbox runner service and its HTTP client.

The worker and web app do not mount the Docker socket. When
``SANDBOX_RUNNER_URL`` is set, they send one validated run request to the
runner service. The runner service is the only process with Docker access.
It enforces per-workspace concurrency, rate and global concurrency quotas and
writes audit events for every accepted, denied, completed and failed run.

API (narrow):
- ``GET /healthz``: liveness check.
- ``POST /v1/runs``: run one strategy request for one workspace.
  Body: ``{"workspace_id": "<uuid>", "request": {code, prices, parameters}}``.
  Requires ``Authorization: Bearer <SANDBOX_RUNNER_TOKEN>``.
"""

import hmac
import json
import logging
import urllib.error
import urllib.request
import uuid
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import SandboxRunRecord, StrategyVersion
from .runner import (
    SANDBOX_CONCURRENCY_MESSAGE,
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategyRunResult,
    StrategySandboxError,
    build_request,
    validate_output,
    validate_request,
    validate_trigger,
)

logger = logging.getLogger(__name__)

RATE_LIMIT_MESSAGE = "Sandbox run quota exceeded. Try again later."
GLOBAL_CONCURRENCY_MESSAGE = "Sandbox runner is busy. Try again later."
GENERIC_SANDBOX_MESSAGE = "The strategy sandbox failed."


def configured_runner() -> StrategyRunner:
    """Return the runner configured by settings.

    In the production stack ``SANDBOX_RUNNER_URL`` points to the dedicated
    runner service. Local development without it uses the direct Docker
    runner, which needs Docker on the host.
    """
    if settings.SANDBOX_RUNNER_URL:
        return RunnerServiceSandboxRunner()
    if settings.SANDBOX_LOCAL_MODE:
        from .local_sandbox import LocalProcessSandboxRunner

        return LocalProcessSandboxRunner()
    from .sandbox import DockerSandboxRunner

    return DockerSandboxRunner()


class RunnerServiceSandboxRunner:
    """Strategy runner that calls the dedicated sandbox runner service."""

    def __init__(
        self,
        *,
        url: str | None = None,
        token: str | None = None,
        timeout: float | None = None,
    ):
        self.url = (url if url is not None else settings.SANDBOX_RUNNER_URL).rstrip("/")
        self.token = token if token is not None else settings.SANDBOX_RUNNER_TOKEN
        self.timeout = timeout if timeout is not None else settings.SANDBOX_RUNNER_TIMEOUT_SECONDS
        if not self.url:
            raise ValueError("Runner service URL is not configured.")
        if self.timeout <= 0:
            raise ValueError("timeout must be greater than zero.")

    def run(self, request) -> StrategyRunResult:
        request = validate_request(request)
        if not request.workspace_id:
            raise StrategySandboxError("Runner service requests need a workspace id.")
        body_payload = {
            "workspace_id": request.workspace_id,
            "request": request.to_payload(),
        }
        # Attribution travels beside the sandbox payload, never inside it.
        if request.strategy_version_id is not None:
            body_payload["strategy_version_id"] = request.strategy_version_id
        if request.trigger:
            body_payload["trigger"] = request.trigger
        body = json.dumps(body_payload, allow_nan=False).encode("utf-8")
        http_request = urllib.request.Request(
            f"{self.url}/v1/runs",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(http_request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = _http_error_detail(exc)
            if exc.code == 429:
                raise StrategyConcurrencyError(detail or RATE_LIMIT_MESSAGE) from exc
            if exc.code == 400:
                raise StrategyInputError(detail or "The sandbox runner rejected the request.") from exc
            if exc.code in (401, 403):
                logger.warning("Sandbox runner authentication failed with HTTP %s", exc.code)
                raise StrategySandboxError("Sandbox runner authentication failed.") from exc
            logger.warning("Sandbox runner returned HTTP %s", exc.code)
            raise StrategySandboxError(GENERIC_SANDBOX_MESSAGE) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning("Sandbox runner is not reachable: %s", exc)
            raise StrategySandboxError("The sandbox runner is not available.") from exc
        except (UnicodeDecodeError, ValueError) as exc:
            raise StrategySandboxError("Sandbox runner returned invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise StrategySandboxError("Sandbox runner returned invalid JSON.")
        return validate_output(payload, expected_length=len(request.prices))


def _http_error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, ValueError):
        return ""
    if isinstance(payload, dict):
        detail = payload.get("detail") or payload.get("error")
        if isinstance(detail, str):
            return detail[:200]
    return ""


def _audit_run(workspace, record, *, action: str, extra: dict | None = None) -> None:
    duration_ms = None
    if record.finished_at is not None:
        duration_ms = max(
            0, int((record.finished_at - record.started_at).total_seconds() * 1000)
        )
    metadata = {"status": record.status, "workspace_id": str(workspace.id)}
    if record.strategy_version_id:
        metadata["strategy_version_id"] = str(record.strategy_version_id)
    if record.trigger:
        metadata["trigger"] = record.trigger
    if duration_ms is not None:
        metadata["duration_ms"] = duration_ms
    if record.error:
        metadata["error"] = record.error[:200]
    if extra:
        metadata.update(extra)
    record_audit_event(
        workspace=workspace,
        action=action,
        actor=None,
        target_type="sandbox_run",
        target_id=str(record.id),
        metadata=metadata,
    )


def _resolve_version(workspace, strategy_version_id):
    """Return the version named by ``strategy_version_id`` in ``workspace``."""
    if strategy_version_id is None:
        return None
    if not isinstance(strategy_version_id, str):
        raise StrategyInputError("strategy_version_id must be a string.")
    try:
        version_uuid = uuid.UUID(strategy_version_id)
    except ValueError:
        raise StrategyInputError(
            "strategy_version_id must be a valid UUID."
        ) from None
    version = StrategyVersion.objects.filter(
        pk=version_uuid, strategy__workspace_id=workspace.pk
    ).first()
    if version is None:
        raise StrategyInputError(
            "strategy_version_id is not valid for this workspace."
        )
    return version


def execute_sandbox_run(
    *,
    workspace_id,
    request,
    runner: StrategyRunner | None = None,
    strategy_version_id=None,
    trigger="",
) -> StrategyRunResult:
    """Run one validated request with quotas, auditing and container isolation.

    ``strategy_version_id`` and ``trigger`` attribute the run record to a
    strategy version that belongs to the same workspace. When omitted they
    fall back to the values carried by ``request``.
    """
    request = validate_request(request)
    try:
        workspace = Workspace.objects.get(pk=workspace_id)
    except (Workspace.DoesNotExist, DjangoValidationError, ValueError, TypeError):
        raise StrategyInputError("workspace_id is not valid.") from None

    if strategy_version_id is None:
        strategy_version_id = request.strategy_version_id
    version = _resolve_version(workspace, strategy_version_id)
    if not trigger:
        trigger = request.trigger
    trigger = validate_trigger(trigger)

    now = timezone.now()
    stale_cutoff = now - timedelta(seconds=settings.SANDBOX_RUNNER_STALE_AFTER_SECONDS)
    minute_ago = now - timedelta(minutes=1)
    worker_limit = settings.SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE
    rate_limit = settings.SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE
    global_limit = settings.SANDBOX_RUNNER_MAX_CONCURRENT_RUNS
    denied_error: Exception | None = None

    with transaction.atomic():
        locked_workspace = Workspace.objects.select_for_update().get(pk=workspace.pk)
        stale_runs = list(
            SandboxRunRecord.objects.select_for_update().filter(
                workspace=locked_workspace,
                status=SandboxRunRecord.Status.RUNNING,
                started_at__lt=stale_cutoff,
            )
        )
        for stale in stale_runs:
            stale.status = SandboxRunRecord.Status.FAILED
            stale.error = "Sandbox run expired before it finished."
            stale.finished_at = now
            stale.save(update_fields=["status", "error", "finished_at"])
            _audit_run(locked_workspace, stale, action="sandbox_run.failed")

        active_for_workspace = SandboxRunRecord.objects.filter(
            workspace=locked_workspace,
            status=SandboxRunRecord.Status.RUNNING,
            started_at__gte=stale_cutoff,
        ).count()
        active_total = SandboxRunRecord.objects.filter(
            status=SandboxRunRecord.Status.RUNNING,
            started_at__gte=stale_cutoff,
        ).count()
        recent_for_workspace = SandboxRunRecord.objects.filter(
            workspace=locked_workspace,
            started_at__gte=minute_ago,
        ).exclude(status=SandboxRunRecord.Status.DENIED).count()

        reason = None
        if worker_limit > 0 and active_for_workspace >= worker_limit:
            reason = SANDBOX_CONCURRENCY_MESSAGE
        elif rate_limit > 0 and recent_for_workspace >= rate_limit:
            reason = RATE_LIMIT_MESSAGE
        elif global_limit > 0 and active_total >= global_limit:
            reason = GLOBAL_CONCURRENCY_MESSAGE

        if reason is not None:
            denied = SandboxRunRecord.objects.create(
                workspace=locked_workspace,
                strategy_version=version,
                trigger=trigger,
                status=SandboxRunRecord.Status.DENIED,
                error=reason[:500],
                started_at=now,
                finished_at=now,
            )
            _audit_run(
                locked_workspace,
                denied,
                action="sandbox_run.denied",
                extra={"reason": reason},
            )
            denied_error = StrategyConcurrencyError(reason)
            run_record = None
        else:
            run_record = SandboxRunRecord.objects.create(
                workspace=locked_workspace,
                strategy_version=version,
                trigger=trigger,
                status=SandboxRunRecord.Status.RUNNING,
                started_at=now,
            )
            _audit_run(locked_workspace, run_record, action="sandbox_run.started")

    if denied_error is not None:
        raise denied_error

    if runner is None:
        from .sandbox import DockerSandboxRunner

        runner = DockerSandboxRunner()
    run_record = SandboxRunRecord.objects.select_related("workspace").get(pk=run_record.pk)
    try:
        result = runner.run(request)
    except StrategyInputError as exc:
        _finish_run(run_record, SandboxRunRecord.Status.FAILED, str(exc))
        raise
    except StrategyConcurrencyError as exc:
        _finish_run(run_record, SandboxRunRecord.Status.FAILED, str(exc))
        raise
    except (StrategySandboxError, StrategyOutputError) as exc:
        logger.warning("Sandbox runner failed for workspace %s: %s", workspace.pk, exc)
        _finish_run(run_record, SandboxRunRecord.Status.FAILED, GENERIC_SANDBOX_MESSAGE)
        raise StrategySandboxError(GENERIC_SANDBOX_MESSAGE) from exc
    except Exception:
        logger.exception("Unexpected sandbox runner failure for workspace %s", workspace.pk)
        _finish_run(run_record, SandboxRunRecord.Status.FAILED, GENERIC_SANDBOX_MESSAGE)
        raise StrategySandboxError(GENERIC_SANDBOX_MESSAGE) from None
    _finish_run(run_record, SandboxRunRecord.Status.SUCCEEDED, "")
    return result


def _finish_run(record: SandboxRunRecord, status: str, error: str) -> None:
    with transaction.atomic():
        record.status = status
        record.error = error[:500]
        record.finished_at = timezone.now()
        record.save(update_fields=["status", "error", "finished_at"])
        _audit_run(
            record.workspace,
            record,
            action=(
                "sandbox_run.completed"
                if status == SandboxRunRecord.Status.SUCCEEDED
                else "sandbox_run.failed"
            ),
        )


class SandboxRunnerRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler for the narrow sandbox runner API."""

    token = ""
    runner_factory = None
    max_request_bytes = 5_000_000
    server_version = "AegisSandboxRunner/1.0"

    def log_message(self, format, *args):  # noqa: A002 - BaseHTTPRequestHandler API
        logger.info("sandbox runner: " + format, *args)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        expected = f"Bearer {self.token}"
        return bool(self.token) and hmac.compare_digest(header, expected)

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not_found", "detail": "Not found."})

    def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path != "/v1/runs":
            self._send_json(404, {"error": "not_found", "detail": "Not found."})
            return
        if not self._authorized():
            self._send_json(
                401,
                {"error": "unauthorized", "detail": "A valid runner token is required."},
            )
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > self.max_request_bytes:
            self._send_json(
                400,
                {"error": "invalid_request", "detail": "Request body is missing or too large."},
            )
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._send_json(
                400, {"error": "invalid_request", "detail": "Request body must be valid JSON."}
            )
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("request"), dict):
            self._send_json(
                400,
                {
                    "error": "invalid_request",
                    "detail": "Body needs workspace_id and a request object.",
                },
            )
            return
        workspace_id = payload.get("workspace_id")
        request_payload = payload["request"]
        strategy_version_id = payload.get("strategy_version_id")
        trigger = payload.get("trigger", "")
        try:
            request = build_request(
                code=request_payload.get("code"),
                prices=request_payload.get("prices"),
                parameters=request_payload.get("parameters", {}),
                workspace_id=workspace_id if isinstance(workspace_id, str) else None,
                strategy_version_id=strategy_version_id,
                trigger=trigger,
                state=request_payload.get("state"),
            )
            if not isinstance(workspace_id, str):
                raise StrategyInputError("workspace_id must be a string.")
            runner = self.runner_factory() if self.runner_factory else None
            result = execute_sandbox_run(
                workspace_id=workspace_id,
                request=request,
                runner=runner,
                strategy_version_id=strategy_version_id,
                trigger=trigger,
            )
        except StrategyInputError as exc:
            self._send_json(400, {"error": "invalid_request", "detail": str(exc)})
            return
        except StrategyConcurrencyError as exc:
            self._send_json(429, {"error": "quota", "detail": str(exc)})
            return
        except (StrategySandboxError, StrategyOutputError) as exc:
            logger.warning("Sandbox runner request failed: %s", exc)
            self._send_json(
                502, {"error": "sandbox", "detail": GENERIC_SANDBOX_MESSAGE}
            )
            return
        response = {"signals": result.signals}
        if result.state is not None:
            response["state"] = result.state
        self._send_json(200, response)


def _safe_runner_url(url: str) -> str:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return url
    return f"{parts.scheme}://{parts.netloc}"


def runner_health(workspace, *, now=None) -> dict:
    """Return runner mode, reachability and recent run counts for a workspace."""
    now = now or timezone.now()
    service_url = (settings.SANDBOX_RUNNER_URL or "").rstrip("/")
    if service_url:
        mode = "service"
    elif settings.SANDBOX_LOCAL_MODE:
        mode = "local"
    else:
        mode = "direct"
    reachable = None
    if service_url:
        try:
            with urllib.request.urlopen(
                f"{service_url}/healthz", timeout=2
            ) as response:
                status = getattr(response, "status", 200)
                reachable = status < 400
        except Exception:  # noqa: BLE001 - health check must not fail the page.
            reachable = False
    since = now - timedelta(hours=24)
    records = SandboxRunRecord.objects.filter(workspace=workspace)
    recent = records.filter(started_at__gte=since)
    counts = {
        status_value: recent.filter(status=status_value).count()
        for status_value in SandboxRunRecord.Status.values
    }
    latest_runs = [
        {
            "id": str(record.id),
            "status": record.status,
            "trigger": record.trigger,
            "strategy_version_id": (
                str(record.strategy_version_id) if record.strategy_version_id else None
            ),
            "error": record.error,
            "started_at": record.started_at.isoformat(),
            "finished_at": record.finished_at.isoformat() if record.finished_at else None,
        }
        for record in records.order_by("-started_at", "-id")[:10]
    ]
    if mode == "service" and not reachable:
        health = "error"
    elif counts.get(SandboxRunRecord.Status.FAILED, 0) or counts.get(
        SandboxRunRecord.Status.DENIED, 0
    ):
        health = "warning"
    else:
        health = "ok"
    return {
        "checked_at": now.isoformat(),
        "status": health,
        "mode": mode,
        "service_configured": bool(service_url),
        "service_url": _safe_runner_url(service_url) if service_url else "",
        "service_reachable": reachable,
        "recent_counts": counts,
        "last_24_hours": {
            "succeeded": counts.get(SandboxRunRecord.Status.SUCCEEDED, 0),
            "failed": counts.get(SandboxRunRecord.Status.FAILED, 0),
            "denied": counts.get(SandboxRunRecord.Status.DENIED, 0),
            "running": counts.get(SandboxRunRecord.Status.RUNNING, 0),
        },
        "recent_runs": latest_runs,
        "limits": {
            "max_concurrent_runs_per_workspace": settings.SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE,
            "max_runs_per_minute": settings.SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE,
            "max_concurrent_runs": settings.SANDBOX_RUNNER_MAX_CONCURRENT_RUNS,
        },
    }


def make_handler(*, token: str, runner_factory=None, max_request_bytes: int):
    """Return a handler class bound to one token and runner factory."""

    class BoundHandler(SandboxRunnerRequestHandler):
        pass

    BoundHandler.token = token
    BoundHandler.runner_factory = staticmethod(runner_factory) if runner_factory else None
    BoundHandler.max_request_bytes = max_request_bytes
    return BoundHandler


def serve(*, token: str, host: str, port: int, runner_factory=None, max_request_bytes: int):
    handler = make_handler(
        token=token,
        runner_factory=runner_factory,
        max_request_bytes=max_request_bytes,
    )
    server = ThreadingHTTPServer((host, port), handler)
    logger.info("Sandbox runner service listening on %s:%s", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
