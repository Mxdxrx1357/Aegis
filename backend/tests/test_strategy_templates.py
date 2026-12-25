from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.models import Strategy, StrategyVersion
from apps.strategies.templates import TEMPLATES
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


def make_user(email: str) -> User:
    return User.objects.create_user(email=email)


class StrategyTemplateApiTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.viewer = make_user("viewer@example.com")
        self.outsider = make_user("outsider@example.com")
        self.workspace = create_workspace(name="Trading Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()

    def test_list_requires_authentication(self):
        response = self.client.get("/api/v1/strategy-templates/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_returns_templates(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get("/api/v1/strategy-templates/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), len(TEMPLATES))
        self.assertEqual(response.data[0]["id"], TEMPLATES[0]["id"])

    def test_clone_creates_strategy_with_version(self):
        self.client.force_authenticate(user=self.owner)
        url = reverse(
            "strategies:from-template", kwargs={"workspace_id": self.workspace.id}
        )
        response = self.client.post(
            url,
            {"template_id": TEMPLATES[0]["id"], "name": "My Momentum"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        strategy = Strategy.objects.get(pk=response.data["id"])
        self.assertEqual(strategy.name, "My Momentum")
        self.assertEqual(strategy.versions.count(), 1)
        self.assertEqual(strategy.versions.first().code, TEMPLATES[0]["code"])

    def test_viewer_cannot_clone(self):
        self.client.force_authenticate(user=self.viewer)
        url = reverse(
            "strategies:from-template", kwargs={"workspace_id": self.workspace.id}
        )
        response = self.client.post(
            url,
            {"template_id": TEMPLATES[0]["id"], "name": "My Momentum"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_clone_rejects_unknown_template(self):
        self.client.force_authenticate(user=self.owner)
        url = reverse(
            "strategies:from-template", kwargs={"workspace_id": self.workspace.id}
        )
        response = self.client.post(
            url, {"template_id": "nope", "name": "X"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_member_cannot_clone(self):
        self.client.force_authenticate(user=self.outsider)
        url = reverse(
            "strategies:from-template", kwargs={"workspace_id": self.workspace.id}
        )
        response = self.client.post(
            url,
            {"template_id": TEMPLATES[0]["id"], "name": "My Momentum"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)