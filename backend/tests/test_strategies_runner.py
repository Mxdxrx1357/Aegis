"""Tests for the strategy runner interface, validation and sandbox runner.

No test needs Docker or a network. The Docker runner tests replace
``subprocess.run`` with a fake.
"""

import json
import subprocess
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.accounts.models import User
from apps.strategies import state as state_store
from apps.strategies.models import SandboxRunRecord, StrategyState
from apps.strategies.runner import (
    RUN_TRIGGERS,
    FakeStrategyRunner,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunRequest,
    StrategySandboxError,
    build_request,
    run_strategy_version,
    state_mode_for_trigger,
    validate_output,
    validate_parameters,
    validate_prices,
    validate_trigger,
)
from apps.strategies.sandbox import (
    DEFAULT_SECCOMP_PROFILE,
    MAX_STDERR_CHARS,
    DockerSandboxRunner,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class BuildRequestTests(SimpleTestCase):
    def test_builds_valid_request(self):
        request = build_request(
            code="return [0]",
            prices=[100, 101.5],
            parameters={"window": 5, "nested": {"flag": True, "limit": None}},
        )

        self.assertEqual(request.code, "return [0]")
        self.assertEqual(request.prices, [100.0, 101.5])
        self.assertEqual(request.parameters["window"], 5)
        self.assertEqual(
            request.to_payload(),
            {
                "code": "return [0]",
                "prices": [100.0, 101.5],
                "parameters": {"window": 5, "nested": {"flag": True, "limit": None}},
            },
        )

    def test_prices_may_be_a_tuple_and_parameters_default_to_empty_object(self):
        request = build_request(code="return []", prices=(1, 2))

        self.assertEqual(request.prices, [1.0, 2.0])
        self.assertEqual(request.parameters, {})

    def test_attribution_defaults_validate_and_stay_out_of_sandbox_payload(self):
        request = build_request(code="return []", prices=[1])
        self.assertIsNone(request.strategy_version_id)
        self.assertEqual(request.trigger, "")
        self.assertEqual(set(request.to_payload()), {"code", "prices", "parameters"})

        version_id = "6f8a1d2e-3c4b-4a59-9e0f-1a2b3c4d5e6f"
        attributed = build_request(
            code="return []",
            prices=[1],
            strategy_version_id=version_id.upper(),
            trigger="paper",
        )
        self.assertEqual(attributed.strategy_version_id, version_id)
        self.assertEqual(attributed.trigger, "paper")
        self.assertEqual(
            set(attributed.to_payload()), {"code", "prices", "parameters"}
        )

        for bad in ("", "not-a-uuid", 123, True):
            with self.assertRaises(StrategyInputError, msg=repr(bad)):
                build_request(
                    code="return []", prices=[1], strategy_version_id=bad
                )
        for bad in ("manual", "other", 5, True):
            with self.assertRaises(StrategyInputError, msg=repr(bad)):
                build_request(code="return []", prices=[1], trigger=bad)

    def test_state_is_optional_and_only_in_payload_when_non_empty(self):
        request = build_request(code="return []", prices=[1])
        self.assertEqual(request.state, {})
        self.assertEqual(set(request.to_payload()), {"code", "prices", "parameters"})

        with_state = build_request(
            code="return []", prices=[1], state={"last": 100.5, "count": 2}
        )
        self.assertEqual(with_state.state, {"last": 100.5, "count": 2})
        self.assertEqual(with_state.to_payload()["state"], {"last": 100.5, "count": 2})
        self.assertEqual(
            build_request(code="return []", prices=[1], state={}).to_payload(),
            request.to_payload(),
        )
        self.assertEqual(
            build_request(code="return []", prices=[1], state=None).state, {}
        )

    def test_rejects_bad_state(self):
        # The limit is measured on compact JSON with sorted keys.
        exact = {"blob": "x" * (4096 - len('{"blob":""}'))}
        self.assertEqual(len(build_request(code="return []", prices=[1], state=exact).state["blob"]), 4085)
        bad_inputs = [
            "state",
            [],
            5,
            {"bad": float("nan")},
            {"bad": float("inf")},
            {1: "numeric key"},
            {"nested": (1, 2)},
            {"blob": "x" * 4086},
        ]
        for state in bad_inputs:
            with self.assertRaises(StrategyInputError, msg=repr(state)[:60]):
                build_request(code="return []", prices=[1], state=state)

    def test_run_triggers_match_run_record_choices(self):
        self.assertEqual(RUN_TRIGGERS, tuple(SandboxRunRecord.Trigger.values))
        self.assertEqual(validate_trigger(None), "")
        self.assertEqual(validate_trigger(""), "")
        self.assertEqual(validate_trigger("schedule"), "schedule")

    def test_rejects_bad_code(self):
        for code in ("", "   ", None, 123):
            with self.assertRaises(StrategyInputError):
                build_request(code=code, prices=[100])

    def test_rejects_bad_prices(self):
        bad_inputs = [
            "100",
            b"100",
            [],
            None,
            [100, "101"],
            [100, True],
            [100, float("nan")],
            [100, float("inf")],
            [100, 0],
            [100, -5],
        ]
        for prices in bad_inputs:
            with self.assertRaises(StrategyInputError, msg=str(prices)):
                validate_prices(prices)

    def test_rejects_bad_parameters(self):
        bad_inputs = [
            [1, 2],
            "window=5",
            None,
            {1: "int key"},
            {"window": float("nan")},
            {"window": float("inf")},
            {"window": object()},
            {"window": (1, 2)},
        ]
        for parameters in bad_inputs:
            with self.assertRaises(StrategyInputError, msg=str(parameters)):
                validate_parameters(parameters)


class ValidateOutputTests(SimpleTestCase):
    def test_accepts_valid_signals(self):
        result = validate_output({"signals": [-1, 0, 1]}, expected_length=3)

        self.assertEqual(result.signals, [-1, 0, 1])

    def test_accepts_valid_state_beside_signals(self):
        result = validate_output(
            {"signals": [0, 1], "state": {"last": 101.0, "count": 2}},
            expected_length=2,
        )
        self.assertEqual(result.signals, [0, 1])
        self.assertEqual(result.state, {"last": 101.0, "count": 2})

    def test_state_is_none_when_not_returned(self):
        self.assertIsNone(validate_output({"signals": [0]}, expected_length=1).state)

    def test_rejects_bad_or_oversize_output_state(self):
        for state in ("x", [1], 5, None, {"bad": float("nan")}, {"blob": "x" * 5000}):
            with self.assertRaises(StrategyOutputError, msg=repr(state)[:60]):
                validate_output({"signals": [0], "state": state}, expected_length=1)

    def test_rejects_state_only_output(self):
        with self.assertRaises(StrategyOutputError):
            validate_output({"state": {"a": 1}}, expected_length=1)

    def test_rejects_non_object_or_extra_keys(self):
        for payload in ([0, 1], "signals", {"signals": [0], "extra": 1}):
            with self.assertRaises(StrategyOutputError):
                validate_output(payload, expected_length=1)

    def test_rejects_missing_or_non_list_signals(self):
        for payload in ({}, {"signals": "0"}, {"signals": 0}):
            with self.assertRaises(StrategyOutputError):
                validate_output(payload, expected_length=1)

    def test_rejects_wrong_signal_count(self):
        with self.assertRaises(StrategyOutputError) as ctx:
            validate_output({"signals": [0, 1]}, expected_length=3)
        self.assertIn("3", str(ctx.exception))

    def test_rejects_signals_outside_allowed_values(self):
        for signal in (2, -2, 0.5, 1.0, True, "1", None):
            with self.assertRaises(StrategyOutputError, msg=str(signal)):
                validate_output({"signals": [signal]}, expected_length=1)


class FakeStrategyRunnerTests(SimpleTestCase):
    def test_returns_configured_signals_and_records_calls(self):
        runner = FakeStrategyRunner(signals=[1, 0])
        request = build_request(code="return []", prices=[100, 101])

        result = runner.run(request)

        self.assertEqual(result.signals, [1, 0])
        self.assertEqual(runner.calls, [request])

    def test_defaults_to_flat_signals_for_each_price(self):
        runner = FakeStrategyRunner()

        result = runner.run(build_request(code="return []", prices=[1, 2, 3]))

        self.assertEqual(result.signals, [0, 0, 0])

    def test_raises_configured_error(self):
        runner = FakeStrategyRunner(error=StrategySandboxError("down"))

        with self.assertRaises(StrategySandboxError):
            runner.run(build_request(code="return []", prices=[100]))

    def test_invalid_configured_signals_raise_output_error(self):
        runner = FakeStrategyRunner(signals=[1])

        with self.assertRaises(StrategyOutputError):
            runner.run(build_request(code="return []", prices=[100, 101]))


class StateModeTests(SimpleTestCase):
    def test_state_modes_follow_trigger(self):
        for trigger in ("paper", "broker", "schedule"):
            self.assertEqual(state_mode_for_trigger(trigger), "read_write")
        for trigger in ("api", "backtest", ""):
            self.assertEqual(state_mode_for_trigger(trigger), "isolated")


class RunStrategyVersionTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(email="owner@example.com")
        workspace = create_workspace(name="Trading Desk", owner=owner)
        strategy = create_strategy(workspace=workspace, name="Momentum", created_by=owner)
        self.version = add_strategy_version(
            strategy=strategy,
            code="return [0] * len(prices)",
            parameters={"window": 5, "threshold": 0.01},
            created_by=owner,
        )

    def test_runs_version_with_its_parameters(self):
        runner = FakeStrategyRunner(signals=[1, 0])

        result = run_strategy_version(
            version=self.version, prices=[100, 101], runner=runner
        )

        self.assertEqual(result.signals, [1, 0])
        self.assertEqual(len(runner.calls), 1)
        request = runner.calls[0]
        self.assertEqual(request.code, self.version.code)
        self.assertEqual(request.prices, [100.0, 101.0])
        self.assertEqual(request.parameters, {"window": 5, "threshold": 0.01})

    def test_run_names_the_version_and_trigger_for_attribution(self):
        runner = FakeStrategyRunner()

        run_strategy_version(version=self.version, prices=[100], runner=runner)
        request = runner.calls[0]
        self.assertEqual(request.strategy_version_id, str(self.version.pk))
        self.assertEqual(request.trigger, "api")
        self.assertEqual(
            request.workspace_id, str(self.version.strategy.workspace_id)
        )

        run_strategy_version(
            version=self.version, prices=[100], runner=runner, trigger="paper"
        )
        self.assertEqual(runner.calls[1].trigger, "paper")

        with self.assertRaises(StrategyInputError):
            run_strategy_version(
                version=self.version, prices=[100], runner=runner, trigger="bogus"
            )
        self.assertEqual(len(runner.calls), 2)

    def test_caller_parameters_override_version_defaults(self):
        runner = FakeStrategyRunner()

        run_strategy_version(
            version=self.version,
            prices=[100, 101, 102],
            runner=runner,
            parameters={"window": 10, "fast": 3},
        )

        self.assertEqual(
            runner.calls[0].parameters, {"window": 10, "threshold": 0.01, "fast": 3}
        )

    def test_invalid_input_raises_before_runner_is_called(self):
        runner = FakeStrategyRunner()

        with self.assertRaises(StrategyInputError):
            run_strategy_version(version=self.version, prices=[100, -1], runner=runner)
        with self.assertRaises(StrategyInputError):
            run_strategy_version(
                version=self.version,
                prices=[100],
                runner=runner,
                parameters=[1, 2],
            )

        self.assertEqual(runner.calls, [])

    def test_runner_errors_propagate(self):
        output_runner = FakeStrategyRunner(signals=[1])
        with self.assertRaises(StrategyOutputError):
            run_strategy_version(version=self.version, prices=[100, 101], runner=output_runner)

        sandbox_runner = FakeStrategyRunner(error=StrategySandboxError("boom"))
        with self.assertRaises(StrategySandboxError):
            run_strategy_version(version=self.version, prices=[100], runner=sandbox_runner)

    def test_paper_run_loads_and_saves_state_with_increasing_revision(self):
        runner = FakeStrategyRunner(signals=[1], state={"last": 100.0, "count": 1})

        result = run_strategy_version(
            version=self.version, prices=[100], runner=runner, trigger="paper"
        )

        self.assertEqual(result.state, {"last": 100.0, "count": 1})
        self.assertEqual(runner.calls[0].state, {})
        self.assertNotIn("state", runner.calls[0].to_payload())
        row = StrategyState.objects.get(strategy_version=self.version)
        self.assertEqual(row.data, {"last": 100.0, "count": 1})
        self.assertEqual(row.revision, 1)

        second = FakeStrategyRunner(signals=[1], state={"last": 101.0, "count": 2})
        run_strategy_version(
            version=self.version, prices=[101], runner=second, trigger="paper"
        )
        self.assertEqual(second.calls[0].state, {"last": 100.0, "count": 1})
        self.assertEqual(second.calls[0].to_payload()["state"], {"last": 100.0, "count": 1})
        row.refresh_from_db()
        self.assertEqual(row.data, {"last": 101.0, "count": 2})
        self.assertEqual(row.revision, 2)

    def test_paper_run_without_returned_state_keeps_stored_state(self):
        state_store.save_state(self.version.pk, {"last": 99.0}, expected_revision=0)
        runner = FakeStrategyRunner(signals=[0])

        result = run_strategy_version(
            version=self.version, prices=[100], runner=runner, trigger="paper"
        )

        self.assertIsNone(result.state)
        self.assertEqual(runner.calls[0].state, {"last": 99.0})
        row = StrategyState.objects.get(strategy_version=self.version)
        self.assertEqual(row.data, {"last": 99.0})
        self.assertEqual(row.revision, 1)

    def test_isolated_runs_ignore_stored_and_returned_state(self):
        state_store.save_state(self.version.pk, {"last": 99.0}, expected_revision=0)
        for trigger in ("api", "backtest"):
            runner = FakeStrategyRunner(signals=[0], state={"last": 1.0})
            result = run_strategy_version(
                version=self.version, prices=[100], runner=runner, trigger=trigger
            )
            self.assertEqual(result.state, {"last": 1.0})
            self.assertEqual(runner.calls[-1].state, {})
            self.assertNotIn("state", runner.calls[-1].to_payload())
        row = StrategyState.objects.get(strategy_version=self.version)
        self.assertEqual(row.data, {"last": 99.0})
        self.assertEqual(row.revision, 1)

    def test_isolated_trigger_creates_no_state_row(self):
        runner = FakeStrategyRunner(signals=[0], state={"last": 1.0})
        run_strategy_version(
            version=self.version, prices=[100], runner=runner, trigger="api"
        )
        self.assertFalse(StrategyState.objects.filter(strategy_version=self.version).exists())

    def test_state_mode_override_and_invalid_mode(self):
        runner = FakeStrategyRunner(signals=[0], state={"saved": True})
        run_strategy_version(
            version=self.version,
            prices=[100],
            runner=runner,
            trigger="api",
            state_mode="read_write",
        )
        row = StrategyState.objects.get(strategy_version=self.version)
        self.assertEqual(row.data, {"saved": True})

        with self.assertRaises(StrategyInputError):
            run_strategy_version(
                version=self.version, prices=[100], runner=runner, state_mode="write_only"
            )
        self.assertEqual(len(runner.calls), 1)

    def test_stale_state_write_keeps_newer_state_and_logs_warning(self):
        version_pk = self.version.pk

        class RacingRunner(FakeStrategyRunner):
            def run(self, request):
                result = super().run(request)
                state_store.save_state(version_pk, {"winner": "other"}, expected_revision=0)
                return result

        runner = RacingRunner(signals=[0], state={"winner": "mine"})
        with self.assertLogs("apps.strategies.runner", level="WARNING") as logs:
            run_strategy_version(
                version=self.version, prices=[100], runner=runner, trigger="paper"
            )
        self.assertIn("changed during a run", "\n".join(logs.output))
        row = StrategyState.objects.get(strategy_version=self.version)
        self.assertEqual(row.data, {"winner": "other"})
        self.assertEqual(row.revision, 1)


class DockerSandboxRunnerTests(SimpleTestCase):
    def setUp(self):
        self.runner = DockerSandboxRunner(image="aegis-strategy-sandbox:test")
        self.request = build_request(
            code="return [0] * len(prices)",
            prices=[100, 101, 102],
            parameters={"window": 5},
        )

    def fake_completed(self, stdout=b'{"signals": [1, 0, -1]}', stderr=b"", returncode=0):
        return subprocess.CompletedProcess(
            args=[], returncode=returncode, stdout=stdout, stderr=stderr
        )

    def test_command_has_isolation_flags(self):
        command = self.runner.build_command()

        self.assertEqual(command[0], "docker")
        self.assertEqual(command[-1], "aegis-strategy-sandbox:test")
        for flag in (
            "run",
            "--rm",
            "--interactive",
            "--read-only",
            "--log-driver",
        ):
            self.assertIn(flag, command)
        for flag, value in (
            ("--network", "none"),
            ("--user", "65534:65534"),
            ("--memory", "256m"),
            ("--cpus", "1"),
            ("--pids-limit", "64"),
            ("--cap-drop", "ALL"),
        ):
            self.assertEqual(command[command.index(flag) + 1], value)
        self.assertIn("no-new-privileges", command)
        self.assertIn(f"seccomp={DEFAULT_SECCOMP_PROFILE.resolve()}", command)
        self.assertTrue(DEFAULT_SECCOMP_PROFILE.is_file())
        profile = json.loads(DEFAULT_SECCOMP_PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(profile["defaultAction"], "SCMP_ACT_ERRNO")
        allowed = {name for rule in profile["syscalls"] for name in rule["names"]}
        self.assertFalse(allowed & {"socket", "connect", "mount", "ptrace", "setuid"})
        self.assertIn("/tmp:rw,size=16m,noexec,nosuid", command)
        self.assertNotIn("--volume", command)
        self.assertNotIn("-v", command)

    def test_custom_seccomp_profile_is_used_and_missing_profile_fails(self):
        with self.assertRaises(ValueError):
            DockerSandboxRunner(seccomp_profile="/no/such/seccomp.json")

        runner = DockerSandboxRunner(seccomp_profile=DEFAULT_SECCOMP_PROFILE)
        self.assertIn(f"seccomp={DEFAULT_SECCOMP_PROFILE.resolve()}", runner.build_command())

    def test_custom_docker_command_is_used(self):
        runner = DockerSandboxRunner(docker_command=["podman"])

        self.assertEqual(runner.build_command()[0], "podman")

    def test_runs_container_and_returns_signals(self):
        with patch(
            "apps.strategies.sandbox.subprocess.run",
            return_value=self.fake_completed(),
        ) as mocked:
            result = self.runner.run(self.request)

        self.assertEqual(result.signals, [1, 0, -1])
        mocked.assert_called_once()
        args, kwargs = mocked.call_args
        self.assertEqual(args[0], self.runner.build_command())
        self.assertEqual(kwargs["timeout"], self.runner.timeout)
        self.assertTrue(kwargs["capture_output"])
        self.assertFalse(kwargs["check"])
        sent = json.loads(kwargs["input"].decode("utf-8"))
        self.assertEqual(
            sent,
            {
                "code": "return [0] * len(prices)",
                "prices": [100.0, 101.0, 102.0],
                "parameters": {"window": 5},
            },
        )

    def test_missing_docker_raises_sandbox_error(self):
        with patch(
            "apps.strategies.sandbox.subprocess.run",
            side_effect=FileNotFoundError("docker"),
        ):
            with self.assertRaises(StrategySandboxError) as ctx:
                self.runner.run(self.request)

        self.assertIn("Docker is not available", str(ctx.exception))

    def test_timeout_raises_sandbox_error(self):
        with patch(
            "apps.strategies.sandbox.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="docker", timeout=10),
        ):
            with self.assertRaises(StrategySandboxError) as ctx:
                self.runner.run(self.request)

        self.assertIn("timed out", str(ctx.exception))

    def test_nonzero_exit_includes_code_and_stderr(self):
        completed = self.fake_completed(stdout=b"", stderr=b"Traceback: boom", returncode=1)

        with patch("apps.strategies.sandbox.subprocess.run", return_value=completed):
            with self.assertRaises(StrategySandboxError) as ctx:
                self.runner.run(self.request)

        self.assertIn("code 1", str(ctx.exception))
        self.assertIn("Traceback: boom", str(ctx.exception))

    def test_long_stderr_is_truncated(self):
        completed = self.fake_completed(stdout=b"", stderr=b"x" * 2000, returncode=2)

        with patch("apps.strategies.sandbox.subprocess.run", return_value=completed):
            with self.assertRaises(StrategySandboxError) as ctx:
                self.runner.run(self.request)

        self.assertNotIn("x" * (MAX_STDERR_CHARS + 1), str(ctx.exception))

    def test_oversized_output_raises_sandbox_error(self):
        runner = DockerSandboxRunner(max_output_bytes=10)
        completed = self.fake_completed(stdout=b'{"signals": [0, 0, 0]}')

        with patch("apps.strategies.sandbox.subprocess.run", return_value=completed):
            with self.assertRaises(StrategySandboxError) as ctx:
                runner.run(self.request)

        self.assertIn("exceeded", str(ctx.exception))

    def test_invalid_json_raises_sandbox_error(self):
        for stdout in (b"not json", b"\xff\xfe"):
            completed = self.fake_completed(stdout=stdout)
            with patch("apps.strategies.sandbox.subprocess.run", return_value=completed):
                with self.assertRaises(StrategySandboxError) as ctx:
                    self.runner.run(self.request)
            self.assertIn("invalid JSON", str(ctx.exception))

    def test_invalid_output_schema_raises_output_error(self):
        completed = self.fake_completed(stdout=b'{"signals": [2, 0, 0]}')

        with patch("apps.strategies.sandbox.subprocess.run", return_value=completed):
            with self.assertRaises(StrategyOutputError):
                self.runner.run(self.request)

    def test_invalid_request_raises_before_docker_is_called(self):
        bad_request = StrategyRunRequest(code="   ", prices=[100.0], parameters={})

        with patch("apps.strategies.sandbox.subprocess.run") as mocked:
            with self.assertRaises(StrategyInputError):
                self.runner.run(bad_request)

        mocked.assert_not_called()

    def test_rejects_bad_limits(self):
        with self.assertRaises(ValueError):
            DockerSandboxRunner(timeout=0)
        with self.assertRaises(ValueError):
            DockerSandboxRunner(max_output_bytes=0)
