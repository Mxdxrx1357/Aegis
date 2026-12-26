from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


class CommentTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()
        self.url = reverse(
            "workspace-comments", kwargs={"workspace_id": self.workspace.id}
        )
        self.target_id = "11111111-1111-1111-1111-111111111111"

    def test_member_can_create_and_list_comment(self):
        self.client.force_authenticate(user=self.member)
        created = self.client.post(
            self.url,
            {
                "target_type": "backtest_run",
                "target_id": self.target_id,
                "body": "Looks good.",
            },
            format="json",
        )
        # Target must exist in the workspace.
        self.assertEqual(created.status_code, status.HTTP_404_NOT_FOUND)
        self.client.force_authenticate(user=self.owner)
        # A comment on a strategy version: create a strategy and version first.
        from apps.strategies.services import add_strategy_version, create_strategy

        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return []\n",
            parameters={},
            created_by=self.owner,
        )
        response = self.client.post(
            self.url,
            {
                "target_type": "strategy_version",
                "target_id": str(version.id),
                "body": "First note",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        listed = self.client.get(
            f"{self.url}?target_type=strategy_version&target_id={version.id}"
        )
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(listed.json()[0]["body"], "First note")

        self.client.force_authenticate(user=self.viewer)
        denied = self.client.post(
            self.url,
            {
                "target_type": "strategy_version",
                "target_id": str(version.id),
                "body": "Nope",
            },
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        comment_id = response.json()["id"]
        self.client.force_authenticate(user=self.member)
        delete_url = reverse(
            "workspace-comment-delete",
            kwargs={"workspace_id": self.workspace.id, "comment_id": comment_id},
        )
        denied_delete = self.client.delete(delete_url)
        self.assertEqual(denied_delete.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.delete(delete_url).status_code, status.HTTP_204_NO_CONTENT)
