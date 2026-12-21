"""Tests for the dedicated sandbox runner service, quotas, audit and API."""

import json
import threading
import urllib.error
import urllib.request
from datetime import timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.models import SandboxRunRecord
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyRunResult,
    StrategySandboxError,
    build_request,
)
from apps.strategies.runner_service import (
    RunnerServiceSandboxRunner,
    execute_sandbox_run,
    make_handler,
)
from apps.workspaces.models import AuditLog
from apps.workspaces.services import create_workspace


@override_settings(
    SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE=2,
    SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE=60,
    SANDBOX_RUNNER_MAX_CONCURRENT_RUNS=8,
    SANDBOX_RUNNER_STALE_AFTER_SECONDS=120,
)
class SandboxRunnerServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id=str(self.workspace.id),
        )

    def test_successful_run_records_audit_and_returns_signals(self):
        result = execute_sandbox_run(
            workspace_id=self.workspace.id,
            request=self.request,
            runner=FakeStrategyRunner(signals=[1, 0]),
        )
        self.assertEqual(result.signals, [1, 0])
        record = SandboxRunRecord.objects.get(workspace=self.workspace)
        self.assertEqual(record.status, SandboxRunRecord.Status.SUCCEEDED)
        self.assertIsNotNone(record.finished_at)
        actions = list(
            AuditLog.objects.filter(workspace=self.workspace).values_list(
                "action", flat=True
            )
        )
        self.assertIn("sandbox_run.started", actions)
        self.assertIn("sandbox_run.completed", actions)

    def test_workspace_concurrency_quota_denies_and_audits(self):
        SandboxRunRecord.objects.create(
            workspace=self.workspace,
            status=SandboxRunRecord.Status.RUNNING,
            started_at=timezone.now(),
        )
        runner = FakeStrategyRunner(signals=[1, 0])
        with override_settings(SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE=1):
            with self.assertRaises(StrategyConcurrencyError) as ctx:
                execute_sandbox_run(
                    workspace_id=self.workspace.id,
                    request=self.request,
                    runner=runner,
                )
        self.assertIn("Too many sandbox runs", str(ctx.exception))
        self.assertEqual(runner.calls, [])
        self.assertTrue(
            SandboxRunRecord.objects.filter(
                workspace=self.workspace, status=SandboxRunRecord.Status.DENIED
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="sandbox_run.denied"
            ).exists()
        )

    def test_rate_quota_denies_second_run_in_one_minute(self):
        with override_settings(SANDBOX_RUNNER_MAX_RUNS_PER_MINUTE=1):
            execute_sandbox_run(
                workspace_id=self.workspace.id,
                request=self.request,
                runner=FakeStrategyRunner(),
            )
            with self.assertRaises(StrategyConcurrencyError) as ctx:
                execute_sandbox_run(
                    workspace_id=self.workspace.id,
                    request=self.request,
                    runner=FakeStrategyRunner(),
                )
        self.assertIn("quota exceeded", str(ctx.exception))
        self.assertEqual(
            SandboxRunRecord.objects.filter(
                workspace=self.workspace, status=SandboxRunRecord.Status.DENIED
            ).count(),
            1,
        )

    def test_global_concurrency_quota_denies_when_other_workspace_is_busy(self):
        other_user = User.objects.create_user(email="other@example.com")
        other = create_workspace(name="Other", owner=other_user)
        SandboxRunRecord.objects.create(
            workspace=other,
            status=SandboxRunRecord.Status.RUNNING,
            started_at=timezone.now(),
        )
        with override_settings(SANDBOX_RUNNER_MAX_CONCURRENT_RUNS=1):
            with self.assertRaises(StrategyConcurrencyError) as ctx:
                execute_sandbox_run(
                    workspace_id=self.workspace.id,
                    request=self.request,
                    runner=FakeStrategyRunner(),
                )
        self.assertIn("busy", str(ctx.exception))
        self.assertTrue(
            SandboxRunRecord.objects.filter(
                workspace=self.workspace, status=SandboxRunRecord.Status.DENIED
            ).exists()
        )

    def test_stale_running_record_is_failed_and_does_not_block(self):
        stale = SandboxRunRecord.objects.create(
            workspace=self.workspace,
            status=SandboxRunRecord.Status.RUNNING,
            started_at=timezone.now() - timedelta(seconds=500),
        )
        result = execute_sandbox_run(
            workspace_id=self.workspace.id,
            request=self.request,
            runner=FakeStrategyRunner(signals=[0, 1]),
        )
        self.assertEqual(result.signals, [0, 1])
        stale.refresh_from_db()
        self.assertEqual(stale.status, SandboxRunRecord.Status.FAILED)
        self.assertIsNotNone(stale.finished_at)
        self.assertIn("expired", stale.error)

    def test_runner_failure_is_recorded_with_generic_error(self):
        with self.assertRaises(StrategySandboxError) as ctx:
            execute_sandbox_run(
                workspace_id=self.workspace.id,
                request=self.request,
                runner=FakeStrategyRunner(error=StrategySandboxError("secret internals")),
            )
        self.assertNotIn("secret", str(ctx.exception))
        record = SandboxRunRecord.objects.get(workspace=self.workspace)
        self.assertEqual(record.status, SandboxRunRecord.Status.FAILED)
        self.assertNotIn("secret", record.error)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="sandbox_run.failed"
            ).exists()
        )

    def test_input_error_and_unknown_workspace(self):
        with self.assertRaises(StrategyInputError):
            execute_sandbox_run(
                workspace_id="00000000-0000-0000-0000-000000000000",
                request=self.request,
                runner=FakeStrategyRunner(),
            )
        bad_request = build_request(
            code="x = 1\n",
            prices=[100],
            parameters={},
            workspace_id=str(self.workspace.id),
        )
        with self.assertRaises(StrategyInputError):
            execute_sandbox_run(
                workspace_id=self.workspace.id,
                request=bad_request,
                runner=FakeStrategyRunner(error=StrategyInputError("bad input")),
            )
        record = SandboxRunRecord.objects.get(
            workspace=self.workspace, status=SandboxRunRecord.Status.FAILED
        )
        self.assertIn("bad input", record.error)


class RunnerServiceHttpTests(SimpleTestCase):
    def setUp(self):
        self.server = None
        self.thread = None
        self.token = "test-runner-token"

    def start_server(self, runner_factory=None):
        handler = make_handler(
            token=self.token,
            runner_factory=runner_factory or (lambda: FakeStrategyRunner(signals=[1, 0])),
            max_request_bytes=10000,
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)

    def http(self, method, path, *, body=None, headers=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers={"Content-Type": "application/json", **(headers or {})},
            method=method,
        )
        return urllib.request.urlopen(request, timeout=5)

    def test_health_is_open_and_runs_need_token(self):
        self.start_server()
        with self.http("GET", "/healthz") as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read()), {"status": "ok"})

        payload = {
            "workspace_id": "workspace-1",
            "request": {"code": "x = 1\n", "prices": [100, 101], "parameters": {}},
        }
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.http("POST", "/v1/runs", body=payload)
        self.assertEqual(ctx.exception.code, 401)

        with patch(
            "apps.strategies.runner_service.execute_sandbox_run",
            return_value=StrategyRunResult(signals=[1, 0]),
        ):
            with self.http(
                "POST",
                "/v1/runs",
                body=payload,
                headers={"Authorization": f"Bearer {self.token}"},
            ) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read()), {"signals": [1, 0]})

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.http(
                    "POST",
                    "/v1/runs",
                    body={"workspace_id": "workspace-1", "request": {"prices": []}},
                    headers={"Authorization": f"Bearer {self.token}"},
                )
            self.assertEqual(ctx.exception.code, 400)

    def test_quota_error_maps_to_429_and_client_raises_concurrency_error(self):
        self.start_server()
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id="workspace-1",
        )
        client = RunnerServiceSandboxRunner(
            url=f"http://127.0.0.1:{self.port}",
            token=self.token,
            timeout=5,
        )
        with patch(
            "apps.strategies.runner_service.execute_sandbox_run",
            side_effect=StrategyConcurrencyError("quota exceeded"),
        ):
            with self.assertRaises(StrategyConcurrencyError) as ctx:
                client.run(request)
        self.assertIn("quota exceeded", str(ctx.exception))

    def test_client_returns_validated_signals_and_maps_auth_failure(self):
        self.start_server()
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id="workspace-1",
        )
        client = RunnerServiceSandboxRunner(
            url=f"http://127.0.0.1:{self.port}",
            token=self.token,
            timeout=5,
        )
        with patch(
            "apps.strategies.runner_service.execute_sandbox_run",
            return_value=StrategyRunResult(signals=[0, 1]),
        ):
            result = client.run(request)
        self.assertEqual(result.signals, [0, 1])

        bad_client = RunnerServiceSandboxRunner(
            url=f"http://127.0.0.1:{self.port}",
            token="wrong-token",
            timeout=5,
        )
        with self.assertRaises(StrategySandboxError) as ctx:
            bad_client.run(request)
        self.assertIn("authentication failed", str(ctx.exception))


class FakeHealthResponse:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class RunnerHealthTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.url = reverse(
            "runner-health", kwargs={"workspace_id": self.workspace.id}
        )
        self.client = APIClient()

    @override_settings(SANDBOX_RUNNER_URL="")
    def test_direct_mode_health_counts_recent_runs(self):
        SandboxRunRecord.objects.create(
            workspace=self.workspace,
            status=SandboxRunRecord.Status.SUCCEEDED,
            finished_at=timezone.now(),
        )
        SandboxRunRecord.objects.create(
            workspace=self.workspace,
            status=SandboxRunRecord.Status.FAILED,
            error="The strategy sandbox failed.",
            finished_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "direct")
        self.assertEqual(response.data["status"], "warning")
        self.assertIsNone(response.data["service_reachable"])
        self.assertEqual(response.data["last_24_hours"]["succeeded"], 1)
        self.assertEqual(response.data["last_24_hours"]["failed"], 1)
        self.assertEqual(len(response.data["recent_runs"]), 2)
        self.assertEqual(response.data["limits"]["max_runs_per_minute"], 60)
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    @override_settings(
        SANDBOX_RUNNER_URL="http://runner:8081",
        SANDBOX_RUNNER_TOKEN="secret-token",
    )
    def test_service_mode_checks_healthz(self):
        self.client.force_authenticate(user=self.owner)
        with patch(
            "apps.strategies.runner_service.urllib.request.urlopen",
            return_value=FakeHealthResponse(200),
        ) as urlopen:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "service")
        self.assertTrue(response.data["service_reachable"])
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["service_url"], "http://runner:8081")
        self.assertEqual(urlopen.call_count, 1)

        with patch(
            "apps.strategies.runner_service.urllib.request.urlopen",
            side_effect=OSError("down"),
        ):
            down = self.client.get(self.url)
        self.assertEqual(down.data["status"], "error")
        self.assertFalse(down.data["service_reachable"])
