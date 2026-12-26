from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Alert
from apps.workspaces.services import add_member, create_workspace


class AlertInboxTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.other = User.objects.create_user(email="other@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.other, role="member")
        self.alert_a = Alert.objects.create(
            workspace=self.workspace,
            kind="test",
            summary="First alert",
            source_type="test",
            source_id="a",
        )
        self.alert_b = Alert.objects.create(
            workspace=self.workspace,
            kind="test",
            summary="Second alert",
            source_type="test",
            source_id="b",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def url(self, name, **extra):
        return reverse(name, kwargs={"workspace_id": self.workspace.id, **extra})

    def test_inbox_counts_unread_and_read_state(self):
        response = self.client.get(self.url("workspace-alert-inbox"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["unread_count"], 2)
        self.assertTrue(all(not row["is_read"] for row in response.json()["alerts"]))

        read_url = reverse(
            "workspace-alert-read",
            kwargs={"workspace_id": self.workspace.id, "alert_id": self.alert_a.id},
        )
        self.assertEqual(self.client.post(read_url).status_code, status.HTTP_200_OK)
        inbox = self.client.get(self.url("workspace-alert-inbox")).json()
        self.assertEqual(inbox["unread_count"], 1)
        row = next(item for item in inbox["alerts"] if item["id"] == str(self.alert_a.id))
        self.assertTrue(row["is_read"])

        unread = self.client.get(
            reverse("workspace-alerts", kwargs={"workspace_id": self.workspace.id})
            + "?status=unread"
        ).json()
        self.assertEqual([item["id"] for item in unread], [str(self.alert_b.id)])

    def test_mark_all_read_is_per_user(self):
        read_all = reverse(
            "workspace-alert-read-all", kwargs={"workspace_id": self.workspace.id}
        )
        self.assertEqual(self.client.post(read_all).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.get(self.url("workspace-alert-inbox")).json()["unread_count"], 0
        )
        other_client = APIClient()
        other_client.force_authenticate(user=self.other)
        self.assertEqual(
            other_client.get(self.url("workspace-alert-inbox")).json()["unread_count"], 2
        )
