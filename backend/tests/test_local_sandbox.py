"""Tests for the desktop local process sandbox runner."""

from django.test import SimpleTestCase, TestCase, override_settings

from apps.strategies.local_sandbox import LocalProcessSandboxRunner
from apps.strategies.runner import (
    StrategyInputError,
    StrategyRunRequest,
    StrategySandboxError,
)
from apps.strategies.runner_service import configured_runner, runner_health

BUY_HOLD = """
def generate_signals(prices, parameters):
    return [1 for _ in prices]
"""


class LocalProcessSandboxRunnerTests(SimpleTestCase):
    def test_runs_strategy_and_returns_signals(self):
        runner = LocalProcessSandboxRunner()
        result = runner.run(
            StrategyRunRequest(code=BUY_HOLD, prices=[1.0, 2.0, 3.0], parameters={})
        )
        self.assertEqual(result.signals, [1, 1, 1])

    def test_state_round_trip_through_local_harness(self):
        runner = LocalProcessSandboxRunner()
        code = (
            "def generate_signals(prices, parameters, state):\n"
            "    count = state.get('count', 0) + 1\n"
            "    return {'signals': [1 for _ in prices], 'state': {'count': count}}\n"
        )
        result = runner.run(
            StrategyRunRequest(
                code=code,
                prices=[1.0, 2.0],
                parameters={},
                state={"count": 4},
            )
        )
        self.assertEqual(result.signals, [1, 1])
        self.assertEqual(result.state, {"count": 5})

        plain = runner.run(
            StrategyRunRequest(
                code=BUY_HOLD,
                prices=[1.0],
                parameters={},
                state={"count": 4},
            )
        )
        self.assertIsNone(plain.state)

    def test_oversize_returned_state_raises_sandbox_error(self):
        runner = LocalProcessSandboxRunner()
        code = (
            "def generate_signals(prices, parameters, state):\n"
            "    return {'signals': [0], 'state': {'blob': 'x' * 5000}}\n"
        )
        with self.assertRaises(StrategySandboxError):
            runner.run(
                StrategyRunRequest(code=code, prices=[1.0], parameters={})
            )

    def test_bad_output_raises_sandbox_error(self):
        runner = LocalProcessSandboxRunner()
        with self.assertRaises(StrategySandboxError):
            runner.run(
                StrategyRunRequest(
                    code="def generate_signals(prices, parameters):\n    return [5]\n",
                    prices=[1.0],
                    parameters={},
                )
            )

    def test_invalid_request_is_rejected_before_run(self):
        runner = LocalProcessSandboxRunner()
        with self.assertRaises(StrategyInputError):
            runner.run(StrategyRunRequest(code=BUY_HOLD, prices=[], parameters={}))

    def test_missing_harness_raises_sandbox_error(self):
        runner = LocalProcessSandboxRunner(harness="/nonexistent/harness.py")
        with self.assertRaises(StrategySandboxError):
            runner.run(
                StrategyRunRequest(code=BUY_HOLD, prices=[1.0], parameters={})
            )

    def test_timeout_raises_sandbox_error(self):
        runner = LocalProcessSandboxRunner(timeout=0.01)
        with self.assertRaises(StrategySandboxError):
            runner.run(
                StrategyRunRequest(code=BUY_HOLD, prices=[1.0], parameters={})
            )


class RunnerSelectionTests(TestCase):
    @override_settings(SANDBOX_RUNNER_URL="", SANDBOX_LOCAL_MODE=True)
    def test_local_mode_selects_local_runner(self):
        self.assertIsInstance(configured_runner(), LocalProcessSandboxRunner)

    @override_settings(SANDBOX_RUNNER_URL="", SANDBOX_LOCAL_MODE=False)
    def test_default_still_selects_docker_runner(self):
        from apps.strategies.sandbox import DockerSandboxRunner

        self.assertIsInstance(configured_runner(), DockerSandboxRunner)

    @override_settings(SANDBOX_RUNNER_URL="", SANDBOX_LOCAL_MODE=True)
    def test_runner_health_reports_local_mode(self):
        from apps.accounts.models import User
        from apps.workspaces.services import create_workspace

        user = User.objects.create_user(email="local-mode@aegis.test", password=None)
        workspace = create_workspace(name="Local", owner=user)
        health = runner_health(workspace)
        self.assertEqual(health["mode"], "local")
        self.assertIsNone(health["service_reachable"])


class Run_ResourceLimitTests(SimpleTestCase):
    def test_rejects_invalid_memory_limit(self):
        with self.assertRaises(ValueError):
            LocalProcessSandboxRunner(memory_limit_mb=8)

    def test_resource_limit_hook_only_on_posix(self):
        import os

        runner = LocalProcessSandboxRunner(memory_limit_mb=64, max_processes=8)
        hook = runner._resource_limits()
        if os.name == "nt":
            self.assertIsNone(hook)
        else:
            self.assertTrue(callable(hook))
