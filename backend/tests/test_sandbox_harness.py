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
