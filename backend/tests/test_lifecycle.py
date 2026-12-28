"""Tests for graceful shutdown of real-time and worker processes (M6)."""

import asyncio
import json
import signal
import threading
import time
import urllib.request
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import yaml
from django.core.management import call_command
from django.test import SimpleTestCase

from apps.strategies.runner import FakeStrategyRunner, StrategyRunResult
from apps.strategies.runner_service import create_server
from config.celery import app
from config.lifecycle import (
    install_stop_handlers,
    restore_stop_handlers,
    run_until_stopped,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class RunUntilStoppedTests(SimpleTestCase):
    def test_returns_result_when_coroutine_finishes(self):
        async def work():
            await asyncio.sleep(0)
            return 7

        self.assertEqual(asyncio.run(run_until_stopped(work())), 7)

    def test_sigterm_cancels_task_so_cleanup_runs(self):
        events = []

        async def work():
            try:
                await asyncio.sleep(60)
            finally:
                events.append("closed")

        async def scenario():
            loop = asyncio.get_running_loop()
            loop.call_later(0.02, signal.raise_signal, signal.SIGTERM)
            return await run_until_stopped(work())

        before = signal.getsignal(signal.SIGTERM)
        self.assertIsNone(asyncio.run(scenario()))
        self.assertEqual(events, ["closed"])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_external_cancellation_is_not_swallowed(self):
        async def work():
            await asyncio.sleep(60)

        async def scenario():
            task = asyncio.create_task(run_until_stopped(work()))
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        asyncio.run(scenario())


class StopHandlerTests(SimpleTestCase):
    def test_sigterm_runs_stop_callback_in_a_thread(self):
        called = threading.Event()
        before = signal.getsignal(signal.SIGTERM)
        previous = install_stop_handlers(called.set)
        try:
            signal.raise_signal(signal.SIGTERM)
            self.assertTrue(called.wait(2))
        finally:
            restore_stop_handlers(previous)
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)


class RealtimeCommandShutdownTests(SimpleTestCase):
    def test_sigterm_stops_realtime_stream_command_cleanly(self):
        stopped = {"closed": False}

        async def fake_supervisor(**kwargs):
            loop = asyncio.get_running_loop()
            loop.call_later(0.02, signal.raise_signal, signal.SIGTERM)
            try:
                await asyncio.sleep(60)
            finally:
                stopped["closed"] = True

        out = StringIO()
        with patch(
            "apps.paper_trading.management.commands.run_realtime_paper_stream."
            "run_stream_supervisor",
            fake_supervisor,
        ):
            call_command("run_realtime_paper_stream", stdout=out)
        self.assertTrue(stopped["closed"])
        self.assertIn("Stopped real-time paper trading stream.", out.getvalue())


class RunnerServerShutdownTests(SimpleTestCase):
    def test_server_close_waits_for_in_flight_run(self):
        started = threading.Event()
        release = threading.Event()

        def slow_run(**_kwargs):
            started.set()
            release.wait(5)
            return StrategyRunResult(signals=[1])

        server = create_server(
            token="test-runner-token",
            host="127.0.0.1",
            port=0,
            runner_factory=FakeStrategyRunner,
            max_request_bytes=10000,
        )
        port = server.server_address[1]
        serve_thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        response = {}

        def send_request():
            payload = {
                "workspace_id": "workspace-1",
                "request": {"code": "x = 1\n", "prices": [100, 101], "parameters": {}},
            }
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/runs",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer test-runner-token",
                },
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=10) as result:
                response["status"] = result.status
                response["body"] = json.loads(result.read())

        request_thread = threading.Thread(target=send_request)
        closing = None
        try:
            with patch(
                "apps.strategies.runner_service.execute_sandbox_run", side_effect=slow_run
            ):
                serve_thread.start()
                request_thread.start()
                self.assertTrue(started.wait(5))

                server.shutdown()
                closing = threading.Thread(target=server.server_close)
                closing.start()
                time.sleep(0.2)
                self.assertTrue(closing.is_alive(), "close must wait for the in-flight run")

                release.set()
                closing.join(timeout=5)
                self.assertFalse(closing.is_alive())
                request_thread.join(timeout=5)
                self.assertEqual(response.get("status"), 200)
                self.assertEqual(response.get("body"), {"signals": [1]})
        finally:
            release.set()
            if closing is not None and closing.is_alive():
                closing.join(timeout=5)
            if serve_thread.is_alive():
                server.shutdown()
            server.server_close()
            serve_thread.join(timeout=5)
            request_thread.join(timeout=5)


class WorkerShutdownConfigurationTests(SimpleTestCase):
    def test_workers_prefetch_one_task(self):
        self.assertEqual(app.conf.worker_prefetch_multiplier, 1)

    def test_compose_gives_long_running_services_time_to_stop(self):
        compose = yaml.safe_load(
            (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
        )
        services = compose["services"]
        for name in ("worker", "worker-backtests", "worker-maintenance"):
            self.assertEqual(services[name].get("stop_grace_period"), "60s", name)
        self.assertEqual(services["runner"].get("stop_grace_period"), "45s")
        self.assertEqual(services["realtime"].get("stop_grace_period"), "20s")
