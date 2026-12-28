"""Tests for the sandbox harness script.

These tests run the harness as a local subprocess with fixed, trusted code
because Docker is not available in the normal test suite. They never touch
the database and never run strategy code from the database.
"""

import json
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

HARNESS = Path(__file__).resolve().parents[2] / "infrastructure" / "docker" / "sandbox" / "harness.py"


def run_harness(payload) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HARNESS)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


class SandboxHarnessTests(SimpleTestCase):
    def test_valid_strategy_returns_signals(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters):\n"
                "    window = parameters.get('window', 1)\n"
                "    return [1 if price >= prices[0] else -1 for price in prices]\n"
            ),
            "prices": [100, 101, 99],
            "parameters": {"window": 2},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"signals": [1, 1, -1]})

    def test_missing_entry_point_fails(self):
        result = run_harness({"code": "x = 1\n", "prices": [100], "parameters": {}})

        self.assertEqual(result.returncode, 1)
        self.assertIn("generate_signals", result.stderr)

    def test_bad_signal_value_fails(self):
        payload = {
            "code": "def generate_signals(prices, parameters):\n    return [2] * len(prices)\n",
            "prices": [100, 101],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 1)
        self.assertIn("signals", result.stderr)

    def test_wrong_signal_length_fails(self):
        payload = {
            "code": "def generate_signals(prices, parameters):\n    return [0]\n",
            "prices": [100, 101],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 1)
        self.assertIn("one signal per price", result.stderr)

    def test_bad_price_fails(self):
        payload = {
            "code": "def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            "prices": [100, 0],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 1)
        self.assertIn("prices", result.stderr)

    def test_strategy_exception_fails_with_message(self):
        payload = {
            "code": "def generate_signals(prices, parameters):\n    raise ValueError('boom')\n",
            "prices": [100],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 1)
        self.assertIn("ValueError: boom", result.stderr)

    def test_state_accepting_strategy_receives_and_returns_state(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters, state):\n"
                "    count = state.get('count', 0) + 1\n"
                "    return {'signals': [0] * len(prices), "
                "'state': {'count': count, 'last': prices[-1]}}\n"
            ),
            "prices": [100, 101],
            "parameters": {},
            "state": {"count": 4, "last": 99},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {"signals": [0, 0], "state": {"count": 5, "last": 101.0}},
        )

    def test_state_is_not_passed_without_explicit_parameter(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters, **kwargs):\n"
                "    assert kwargs == {}\n"
                "    return [0] * len(prices)\n"
            ),
            "prices": [100],
            "parameters": {},
            "state": {"count": 4},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"signals": [0]})

    def test_state_accepting_strategy_may_return_plain_signals(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters, state):\n"
                "    assert state == {'count': 2}\n"
                "    return [1] * len(prices)\n"
            ),
            "prices": [100, 101],
            "parameters": {},
            "state": {"count": 2},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"signals": [1, 1]})

    def test_missing_state_input_defaults_to_empty_object(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters, state):\n"
                "    assert state == {}\n"
                "    return {'signals': [0], 'state': {'started': True}}\n"
            ),
            "prices": [100],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {"signals": [0], "state": {"started": True}},
        )

    def test_output_object_may_hold_signals_without_state(self):
        payload = {
            "code": (
                "def generate_signals(prices, parameters):\n"
                "    return {'signals': [0] * len(prices)}\n"
            ),
            "prices": [100, 101],
            "parameters": {},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"signals": [0, 0]})

    def test_output_object_with_unknown_or_missing_keys_fails(self):
        cases = {
            "unknown": "def generate_signals(prices, parameters):\n    return {'signals': [0], 'extra': 1}\n",
            "missing": "def generate_signals(prices, parameters):\n    return {'state': {'a': 1}}\n",
        }
        for label, code in cases.items():
            with self.subTest(label=label):
                payload = {"code": code, "prices": [100], "parameters": {}}
                result = run_harness(payload)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")

    def test_bad_output_state_fails(self):
        for label, expression in (
            ("list", "[1]"),
            ("nan", "{'v': float('nan')}"),
            ("oversize", "{'blob': 'x' * 5000}"),
            ("tuple", "{'v': (1, 2)}"),
        ):
            with self.subTest(label=label):
                payload = {
                    "code": (
                        "def generate_signals(prices, parameters, state):\n"
                        f"    return {{'signals': [0], 'state': {expression}}}\n"
                    ),
                    "prices": [100],
                    "parameters": {},
                }
                result = run_harness(payload)
                self.assertEqual(result.returncode, 1)
                self.assertIn("state", result.stderr)

    def test_bad_input_state_fails(self):
        for label, state in (("list", [1]), ("oversize", {"blob": "x" * 5000})):
            with self.subTest(label=label):
                payload = {
                    "code": "def generate_signals(prices, parameters):\n    return [0]\n",
                    "prices": [100],
                    "parameters": {},
                    "state": state,
                }
                result = run_harness(payload)
                self.assertEqual(result.returncode, 1)
                self.assertIn("state", result.stderr)

    def test_returned_state_replaces_mutated_input_state(self):
        # Mutating the input state does not affect what the harness emits; only
        # the explicit returned object is serialised.
        payload = {
            "code": (
                "def generate_signals(prices, parameters, state):\n"
                "    state['seen'] = True\n"
                "    return {'signals': [0], 'state': {'nested': {'x': [1, 2]}}}\n"
            ),
            "prices": [100],
            "parameters": {},
            "state": {"count": 1},
        }

        result = run_harness(payload)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {"signals": [0], "state": {"nested": {"x": [1, 2]}}},
        )
