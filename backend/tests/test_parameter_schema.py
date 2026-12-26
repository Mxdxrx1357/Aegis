from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class ParameterSchemaTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={
                "window": 5,
                "threshold": 0.5,
                "enabled": True,
                "label": "fast",
                "bands": [1, 2],
            },
            created_by=self.owner,
        )
        self.client = APIClient()
        self.url = (
            f"/api/v1/workspaces/{self.workspace.id}/strategies/{self.strategy.id}"
            f"/versions/{self.version.id}/parameters/"
        )

    def test_returns_typed_fields_with_defaults(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertEqual(data["version_id"], str(self.version.id))
        fields = {item["name"]: item for item in data["fields"]}
        self.assertEqual(fields["window"]["type"], "integer")
        self.assertEqual(fields["window"]["default"], 5)
        self.assertEqual(fields["threshold"]["type"], "number")
        self.assertEqual(fields["enabled"]["type"], "boolean")
        self.assertTrue(fields["enabled"]["default"])
        self.assertEqual(fields["label"]["type"], "string")
        self.assertEqual(fields["bands"]["type"], "json")

    def test_empty_parameters_returns_empty_fields(self):
        version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={},
            created_by=self.owner,
        )
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(
            f"/api/v1/workspaces/{self.workspace.id}/strategies/{self.strategy.id}"
            f"/versions/{version.id}/parameters/"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["fields"], [])

    def test_non_member_gets_404(self):
        outsider = User.objects.create_user(email="outsider@example.com")
        self.client.force_authenticate(user=outsider)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
