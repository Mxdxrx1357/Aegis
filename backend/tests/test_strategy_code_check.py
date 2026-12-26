from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.services import create_workspace


class StrategyCodeCheckTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "strategies:check-code", kwargs={"workspace_id": self.workspace.id}
        )

    def post(self, code):
        return self.client.post(self.url, {"code": code}, format="json")

    def test_valid_code_passes(self):
        response = self.post(
            "def generate_signals(prices, parameters):\n    return [0] * len(prices)\n"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.json()["valid"])
        self.assertEqual(response.json()["errors"], [])

    def test_syntax_error_reports_line(self):
        response = self.post("def generate_signals(:\n    pass\n")
        data = response.json()
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["line"], 1)
        self.assertIn("Syntax error", data["errors"][0]["message"])

    def test_blocked_import_and_call_are_errors(self):
        response = self.post(
            "import os\n\ndef generate_signals(prices, parameters):\n    os.system('ls')\n    eval('1')\n    return []\n"
        )
        data = response.json()
        self.assertFalse(data["valid"])
        messages = [item["message"] for item in data["errors"]]
        self.assertTrue(any("'os'" in item for item in messages))
        self.assertTrue(any("eval" in item for item in messages))

    def test_missing_function_is_warning(self):
        response = self.post("x = 1\n")
        data = response.json()
        self.assertTrue(data["valid"])
        self.assertTrue(any("generate_signals" in item["message"] for item in data["warnings"]))
