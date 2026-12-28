"""Tests for the dedicated sandbox runner service, quotas, audit and API."""

import json
import threading
import urllib.error
import urllib.request
import uuid
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.observability.metrics import render_metrics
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
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace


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

    def test_state_returned_by_runner_is_passed_through(self):
        result = execute_sandbox_run(
            workspace_id=self.workspace.id,
            request=self.request,
            runner=FakeStrategyRunner(signals=[1, 0], state={"last": 101.0}),
        )
        self.assertEqual(result.signals, [1, 0])
        self.assertEqual(result.state, {"last": 101.0})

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

    def _version(self, workspace, name="Momentum"):
        strategy = create_strategy(workspace=workspace, name=name)
        return add_strategy_version(strategy=strategy, code="return [0] * len(prices)")

    def test_run_record_keeps_version_trigger_and_audit_metadata(self):
        version = self._version(self.workspace)
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id=str(self.workspace.id),
            strategy_version_id=str(version.pk),
            trigger="paper",
        )

        result = execute_sandbox_run(
            workspace_id=self.workspace.id,
            request=request,
            runner=FakeStrategyRunner(signals=[1, 0]),
        )

        self.assertEqual(result.signals, [1, 0])
        record = SandboxRunRecord.objects.get(workspace=self.workspace)
        self.assertEqual(record.strategy_version_id, version.pk)
        self.assertEqual(record.trigger, "paper")
        started = AuditLog.objects.get(
            workspace=self.workspace, action="sandbox_run.started"
        )
        self.assertEqual(started.metadata["strategy_version_id"], str(version.pk))
        self.assertEqual(started.metadata["trigger"], "paper")
        completed = AuditLog.objects.get(
            workspace=self.workspace, action="sandbox_run.completed"
        )
        self.assertEqual(completed.metadata["trigger"], "paper")

    def test_denied_run_keeps_version_and_trigger(self):
        version = self._version(self.workspace)
        SandboxRunRecord.objects.create(
            workspace=self.workspace,
            status=SandboxRunRecord.Status.RUNNING,
            started_at=timezone.now(),
        )
        with override_settings(SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE=1):
            with self.assertRaises(StrategyConcurrencyError):
                execute_sandbox_run(
                    workspace_id=self.workspace.id,
                    request=self.request,
                    runner=FakeStrategyRunner(),
                    strategy_version_id=str(version.pk),
                    trigger="broker",
                )

        denied = SandboxRunRecord.objects.get(
            workspace=self.workspace, status=SandboxRunRecord.Status.DENIED
        )
        self.assertEqual(denied.strategy_version_id, version.pk)
        self.assertEqual(denied.trigger, "broker")

    def test_foreign_version_and_bad_attribution_are_input_errors(self):
        other_user = User.objects.create_user(email="other@example.com")
        other = create_workspace(name="Other", owner=other_user)
        foreign_version = self._version(other)
        runner = FakeStrategyRunner()

        for version_id in (
            str(foreign_version.pk),
            "not-a-uuid",
            "00000000-0000-0000-0000-000000000000",
            5,
        ):
            with self.assertRaises(StrategyInputError, msg=repr(version_id)):
                execute_sandbox_run(
                    workspace_id=self.workspace.id,
                    request=self.request,
                    runner=runner,
                    strategy_version_id=version_id,
                )
        with self.assertRaises(StrategyInputError):
            execute_sandbox_run(
                workspace_id=self.workspace.id,
                request=self.request,
                runner=runner,
                trigger="bogus",
            )
        self.assertEqual(runner.calls, [])
        self.assertEqual(SandboxRunRecord.objects.count(), 0)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action__startswith="sandbox_run."
            ).exists()
        )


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

    def test_attribution_travels_beside_payload_and_is_forwarded(self):
        self.start_server()
        version_id = "6f8a1d2e-3c4b-4a59-9e0f-1a2b3c4d5e6f"
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id="workspace-1",
            strategy_version_id=version_id,
            trigger="paper",
        )
        client = RunnerServiceSandboxRunner(
            url=f"http://127.0.0.1:{self.port}",
            token=self.token,
            timeout=5,
        )

        with patch(
            "apps.strategies.runner_service.execute_sandbox_run",
            return_value=StrategyRunResult(signals=[0, 1]),
        ) as execute:
            result = client.run(request)

        self.assertEqual(result.signals, [0, 1])
        kwargs = execute.call_args.kwargs
        self.assertEqual(kwargs["strategy_version_id"], version_id)
        self.assertEqual(kwargs["trigger"], "paper")
        forwarded = kwargs["request"]
        self.assertEqual(forwarded.strategy_version_id, version_id)
        self.assertEqual(forwarded.trigger, "paper")
        self.assertEqual(
            set(forwarded.to_payload()), {"code", "prices", "parameters"}
        )

    def test_handler_rejects_malformed_attribution(self):
        self.start_server()
        payload = {
            "workspace_id": "workspace-1",
            "request": {"code": "x = 1\n", "prices": [100, 101], "parameters": {}},
            "strategy_version_id": "not-a-uuid",
            "trigger": "paper",
        }
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.http(
                "POST",
                "/v1/runs",
                body=payload,
                headers={"Authorization": f"Bearer {self.token}"},
            )
        self.assertEqual(ctx.exception.code, 400)


    def test_state_travels_with_request_and_response(self):
        self.start_server()
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id="workspace-1",
            state={"count": 2},
        )
        client = RunnerServiceSandboxRunner(
            url=f"http://127.0.0.1:{self.port}",
            token=self.token,
            timeout=5,
        )

        with patch(
            "apps.strategies.runner_service.execute_sandbox_run",
            return_value=StrategyRunResult(signals=[0, 1], state={"count": 3}),
        ) as execute:
            result = client.run(request)

        self.assertEqual(result.signals, [0, 1])
        self.assertEqual(result.state, {"count": 3})
        forwarded = execute.call_args.kwargs["request"]
        self.assertEqual(forwarded.state, {"count": 2})
        self.assertEqual(forwarded.to_payload()["state"], {"count": 2})

    def test_client_omits_empty_state_and_sends_non_empty_state(self):
        captured = []

        class CaptureHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                captured.append(json.loads(self.rfile.read(length)))
                body = b'{"signals": [0, 1]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = RunnerServiceSandboxRunner(
                url=f"http://127.0.0.1:{server.server_address[1]}",
                token=self.token,
                timeout=5,
            )
            base = dict(
                code="x = 1\n",
                prices=[100, 101],
                parameters={},
                workspace_id="workspace-1",
            )
            client.run(build_request(**base))
            client.run(build_request(**base, state={"count": 2}))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.assertNotIn("state", captured[0]["request"])
        self.assertEqual(captured[1]["request"]["state"], {"count": 2})

    def test_handler_rejects_bad_state(self):
        self.start_server()
        payload = {
            "workspace_id": "workspace-1",
            "request": {
                "code": "x = 1\n",
                "prices": [100, 101],
                "parameters": {},
                "state": [1, 2],
            },
        }
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.http(
                "POST",
                "/v1/runs",
                body=payload,
                headers={"Authorization": f"Bearer {self.token}"},
            )
        self.assertEqual(ctx.exception.code, 400)

    def test_handler_rejects_oversize_state(self):
        self.start_server()
        payload = {
            "workspace_id": "workspace-1",
            "request": {
                "code": "x = 1\n",
                "prices": [100, 101],
                "parameters": {},
                "state": {"blob": "x" * 5000},
            },
        }
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.http(
                "POST",
                "/v1/runs",
                body=payload,
                headers={"Authorization": f"Bearer {self.token}"},
            )
        self.assertEqual(ctx.exception.code, 400)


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

    @override_settings(SANDBOX_RUNNER_URL="")
    def test_recent_runs_include_attribution(self):
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        version = add_strategy_version(strategy=strategy, code="return [0]")
        SandboxRunRecord.objects.create(
            workspace=self.workspace,
            strategy_version=version,
            trigger="paper",
            status=SandboxRunRecord.Status.SUCCEEDED,
            finished_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        recent = response.data["recent_runs"][0]
        self.assertEqual(recent["strategy_version_id"], str(version.pk))
        self.assertEqual(recent["trigger"], "paper")


class StrategyRunHistoryApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(
            workspace=self.workspace,
            user=self.viewer,
            role=Membership.Role.VIEWER,
        )
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="return [0]")
        self.other_version = add_strategy_version(
            strategy=self.strategy, code="return [1]"
        )
        self.client = APIClient()
        self.now = timezone.now()

    def runs_url(self, version=None, workspace=None, strategy=None):
        version = version or self.version
        return reverse(
            "strategies:version-runs",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "strategy_id": (strategy or self.strategy).id,
                "version_id": getattr(version, "id", version),
            },
        )

    def record(self, *, version, started_at, status, trigger="", error=""):
        finished = None if status == SandboxRunRecord.Status.RUNNING else started_at + timedelta(seconds=1.5)
        return SandboxRunRecord.objects.create(
            workspace=self.workspace,
            strategy_version=version,
            trigger=trigger,
            status=status,
            error=error,
            started_at=started_at,
            finished_at=finished,
        )

    def test_history_requires_authentication(self):
        self.assertEqual(self.client.get(self.runs_url()).status_code, 403)

    def test_viewer_sees_only_this_versions_runs_newest_first(self):
        older = self.record(
            version=self.version,
            started_at=self.now - timedelta(hours=2),
            status=SandboxRunRecord.Status.SUCCEEDED,
            trigger="paper",
        )
        newer = self.record(
            version=self.version,
            started_at=self.now - timedelta(minutes=5),
            status=SandboxRunRecord.Status.FAILED,
            trigger="api",
            error="The strategy sandbox failed.",
        )
        self.record(
            version=self.other_version,
            started_at=self.now,
            status=SandboxRunRecord.Status.SUCCEEDED,
        )
        self.record(
            version=None,
            started_at=self.now,
            status=SandboxRunRecord.Status.SUCCEEDED,
        )
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.runs_url())

        self.assertEqual(response.status_code, 200)
        runs = response.data
        self.assertEqual([run["id"] for run in runs], [str(newer.id), str(older.id)])
        self.assertEqual(runs[0]["status"], "failed")
        self.assertEqual(runs[0]["trigger"], "api")
        self.assertEqual(runs[0]["strategy_version_id"], str(self.version.pk))
        self.assertEqual(runs[0]["duration_ms"], 1500)
        self.assertEqual(runs[1]["trigger"], "paper")
        self.assertEqual(
            set(runs[0]),
            {
                "id",
                "strategy_version_id",
                "trigger",
                "status",
                "error",
                "started_at",
                "finished_at",
                "duration_ms",
            },
        )

    def test_running_run_has_no_duration_and_limit_applies(self):
        running = self.record(
            version=self.version,
            started_at=self.now,
            status=SandboxRunRecord.Status.RUNNING,
        )
        for minutes in (10, 20):
            self.record(
                version=self.version,
                started_at=self.now - timedelta(minutes=minutes),
                status=SandboxRunRecord.Status.SUCCEEDED,
            )
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.runs_url(), {"limit": "1"})
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], str(running.id))
        self.assertIsNone(response.data[0]["duration_ms"])

        bad = self.client.get(self.runs_url(), {"limit": "abc"})
        self.assertEqual(len(bad.data), 3)

    def test_outsider_and_foreign_version_get_404(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(self.runs_url()).status_code, 404)

        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.get(
                self.runs_url(
                    version=uuid.UUID("00000000-0000-0000-0000-000000000000")
                )
            ).status_code,
            404,
        )


class SandboxRunMetricsTests(TestCase):
    def test_metrics_report_running_and_last_day_runs_by_status(self):
        owner = User.objects.create_user(email="owner@example.com")
        workspace = create_workspace(name="Desk", owner=owner)
        now = timezone.now()
        SandboxRunRecord.objects.create(
            workspace=workspace,
            status=SandboxRunRecord.Status.RUNNING,
            started_at=now,
        )
        SandboxRunRecord.objects.create(
            workspace=workspace,
            status=SandboxRunRecord.Status.SUCCEEDED,
            started_at=now - timedelta(hours=1),
            finished_at=now - timedelta(hours=1) + timedelta(seconds=2),
        )
        SandboxRunRecord.objects.create(
            workspace=workspace,
            status=SandboxRunRecord.Status.FAILED,
            started_at=now - timedelta(hours=30),
            finished_at=now - timedelta(hours=30) + timedelta(seconds=2),
        )
        SandboxRunRecord.objects.create(
            workspace=workspace,
            status=SandboxRunRecord.Status.DENIED,
            started_at=now,
            finished_at=now,
        )

        text = render_metrics()

        self.assertIn("aegis_sandbox_runs_running 1", text)
        self.assertIn('aegis_sandbox_runs_24h{status="succeeded"} 1', text)
        self.assertIn('aegis_sandbox_runs_24h{status="failed"} 0', text)
        self.assertIn('aegis_sandbox_runs_24h{status="denied"} 1', text)
