"""Focused tests for the push alert delivery channel."""

import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.workspaces.models import Alert, AlertDelivery
from apps.workspaces.services import (
    create_workspace,
    process_due_alert_deliveries,
    queue_alert_deliveries,
    raise_alert,
    update_notification_settings,
)


class FakePushResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


@override_settings(PUSH_GATEWAY_URL="https://push.example.test/send")
class PushDeliveryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        from apps.workspaces.models import WorkspaceNotificationSettings

        settings_row, _ = WorkspaceNotificationSettings.objects.get_or_create(workspace=self.workspace)
        settings_row.push_device_tokens = ["device-token-1"]
        settings_row.push_min_severity = "info"
        settings_row.save()

    def test_push_delivery_is_queued_and_sent(self):
        calls = []

        def side_effect(request, timeout=None):
            calls.append(json.loads(request.data.decode("utf-8")))
            return FakePushResponse()

        with patch(
            "apps.workspaces.services.urllib.request.urlopen",
            side_effect=side_effect,
        ):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="boom",
                detail="x",
            )
            queue_alert_deliveries(alert.pk, AlertDelivery.Event.OPENED)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["device_token"], "device-token-1")
        self.assertEqual(calls[0]["title"], "boom")