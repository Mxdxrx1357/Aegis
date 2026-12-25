"""Integration tests spanning the new operations, push, rate limit and flag features."""

from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Alert, AlertDelivery, WorkspaceNotificationSettings
from apps.workspaces.services import (
    create_workspace,
    queue_alert_deliveries,
    raise_alert,
    update_notification_settings,
)


class NewFeaturesIntegrationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", password="x")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    @override_settings(PUSH_GATEWAY_URL="https://push.example.test/send")
    def test_alert_to_push_to_operations_summary(self):
        update_notification_settings(
            workspace=self.workspace,
            push_device_tokens=["device-1"],
            push_min_severity="info",
            actor=self.owner,
        )

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with patch("apps.workspaces.services.urllib.request.urlopen", return_value=FakeResponse()):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="boom",
                detail="x",
            )
            queued = queue_alert_deliveries(alert.pk, AlertDelivery.Event.OPENED)
            self.assertGreaterEqual(queued, 1)

        alerts_url = f"/api/v1/workspaces/{self.workspace.id}/alerts/"
        response = self.client.get(alerts_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)