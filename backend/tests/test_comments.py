from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.services import add_strategy_version, create_strategy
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

    def _create_version(self, workspace=None, owner=None):
        workspace = workspace or self.workspace
        owner = owner or self.owner
        strategy = create_strategy(
            workspace=workspace, name="Momentum", created_by=owner
        )
        return add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return []\n",
            parameters={},
            created_by=owner,
        )

    def _delete_url(self, comment_id, workspace=None):
        return reverse(
            "workspace-comment-delete",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "comment_id": comment_id,
            },
        )

    def test_member_can_create_and_list_comment(self):
        version = self._create_version()
        self.client.force_authenticate(user=self.owner)
        missing_run = self.client.post(
            self.url,
            {
                "target_type": "backtest_run",
                "target_id": self.target_id,
                "body": "Looks good.",
            },
            format="json",
        )
        # Target must exist in the workspace.
        self.assertEqual(missing_run.status_code, status.HTTP_404_NOT_FOUND)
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
        denied_delete = self.client.delete(self._delete_url(comment_id))
        self.assertEqual(denied_delete.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=self.owner)
        deleted = self.client.delete(self._delete_url(comment_id))
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        listed = self.client.get(
            f"{self.url}?target_type=strategy_version&target_id={version.id}"
        )
        self.assertEqual(listed.json(), [])

    def test_empty_and_too_long_body_rejected_and_body_is_trimmed(self):
        version = self._create_version()
        self.client.force_authenticate(user=self.member)
        for body in ("   ", "x" * 2001):
            response = self.client.post(
                self.url,
                {
                    "target_type": "strategy_version",
                    "target_id": str(version.id),
                    "body": body,
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        created = self.client.post(
            self.url,
            {
                "target_type": "strategy_version",
                "target_id": str(version.id),
                "body": "  My own note  ",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.json()["body"], "My own note")
        self.assertEqual(created.json()["author_email"], "member@example.com")
        delete_url = self._delete_url(created.json()["id"])
        self.assertEqual(self.client.delete(delete_url).status_code, status.HTTP_204_NO_CONTENT)

    def test_invalid_target_type_and_missing_target_rejected(self):
        self.client.force_authenticate(user=self.owner)
        for query in (
            f"target_type=bogus&target_id={self.target_id}",
            f"target_type=strategy_version&target_id=nope",
            "target_type=strategy_version",
            "target_id=" + self.target_id,
        ):
            response = self.client.get(f"{self.url}?{query}")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        missing = self.client.post(
            self.url,
            {
                "target_type": "backtest_run",
                "target_id": self.target_id,
                "body": "Note",
            },
            format="json",
        )
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)

    def test_comments_are_scoped_to_workspace(self):
        other_owner = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_owner)
        version = self._create_version()
        self.client.force_authenticate(user=self.owner)
        created = self.client.post(
            self.url,
            {
                "target_type": "strategy_version",
                "target_id": str(version.id),
                "body": "Private note",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        comment_id = created.json()["id"]

        self.client.force_authenticate(user=other_owner)
        other_url = reverse(
            "workspace-comments", kwargs={"workspace_id": other_workspace.id}
        )
        cross_post = self.client.post(
            other_url,
            {
                "target_type": "strategy_version",
                "target_id": str(version.id),
                "body": "Cross workspace note",
            },
            format="json",
        )
        self.assertEqual(cross_post.status_code, status.HTTP_404_NOT_FOUND)
        listed = self.client.get(
            f"{other_url}?target_type=strategy_version&target_id={version.id}"
        )
        self.assertEqual(listed.json(), [])
        cross_delete = self.client.delete(
            self._delete_url(comment_id, workspace=other_workspace)
        )
        self.assertEqual(cross_delete.status_code, status.HTTP_404_NOT_FOUND)
