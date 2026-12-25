from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import create_workspace, record_audit_event


class AuditExportTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        from apps.workspaces.services import add_member
        from apps.workspaces.models import Membership
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        record_audit_event(
            workspace=self.workspace,
            action="paper.order.filled",
            actor=self.owner,
            target_type="paper_order",
            target_id="order-1",
            metadata={"symbol": "BTCUSDT"},
        )
        self.client = APIClient()

    def export_url(self, fmt=None):
        url = reverse("workspaces:workspace-audit-export", kwargs={"workspace_id": self.workspace.id})
        if fmt:
            return f"{url}?format={fmt}"
        return url

    def test_csv_export_requires_write_role(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.export_url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_csv_export_returns_csv(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.export_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("text/csv", response["Content-Type"])
        body = b"".join(response.streaming_content).decode()
        self.assertIn("paper.order.filled", body)
        self.assertIn("BTCUSDT", body)

    def test_json_export_returns_ndjson(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.export_url("json"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("application/x-ndjson", response["Content-Type"])
        body = b"".join(response.streaming_content).decode()
        self.assertIn("paper.order.filled", body)

    def test_export_rejects_unknown_format(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.export_url("xml"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)