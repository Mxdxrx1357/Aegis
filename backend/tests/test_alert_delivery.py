"""Tests for workspace alert email and webhook delivery."""

import json
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Alert, AlertDelivery, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    raise_alert,
    resolve_alert,
    resolve_alerts,
    update_notification_settings,
)


class FakeWebhookResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AlertDeliveryTests(TestCase):
    def setUp(self):
        mail.outbox.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.admin = User.objects.create_user(email="admin@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.admin, role=Membership.Role.ADMIN)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()
        self.webhooks = []

    def webhook_side_effect(self, request, timeout=None):
        self.webhooks.append(
            {
                "url": request.full_url,
                "payload": json.loads(request.data.decode("utf-8")),
                "timeout": timeout,
            }
        )
        return FakeWebhookResponse()

    def test_open_alert_sends_email_and_webhook_once_then_resolve_notice_once(self):
        update_notification_settings(
            workspace=self.workspace,
            email_enabled=True,
            webhook_url="https://hooks.example.test/aegis",
            actor=self.owner,
        )
        with (
            patch(
                "apps.workspaces.services.urllib.request.urlopen",
                side_effect=self.webhook_side_effect,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="Link failed",
                detail="sandbox down",
                source_type="paper_strategy_link",
                source_id="link-1",
            )

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            sorted(message.to[0] for message in mail.outbox),
            ["admin@example.com", "owner@example.com"],
        )
        self.assertIn("[Aegis] OPEN", mail.outbox[0].subject)
        self.assertEqual(len(self.webhooks), 1)
        self.assertEqual(self.webhooks[0]["payload"]["event"], "opened")
        self.assertEqual(self.webhooks[0]["payload"]["alert_id"], str(alert.id))
        self.assertEqual(self.webhooks[0]["payload"]["workspace_id"], str(self.workspace.id))
        self.assertEqual(
            AlertDelivery.objects.filter(alert=alert, status="sent").count(), 3
        )

        # A repeated update of the same open alert sends nothing new.
        with (
            patch(
                "apps.workspaces.services.urllib.request.urlopen",
                side_effect=self.webhook_side_effect,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            same = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="Link failed again",
                detail="still down",
                source_type="paper_strategy_link",
                source_id="link-1",
            )
        self.assertEqual(same.id, alert.id)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(len(self.webhooks), 1)
        self.assertEqual(AlertDelivery.objects.filter(alert=alert).count(), 3)

        with (
            patch(
                "apps.workspaces.services.urllib.request.urlopen",
                side_effect=self.webhook_side_effect,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            resolved = resolve_alerts(
                workspace=self.workspace,
                source_type="paper_strategy_link",
                source_id="link-1",
            )
        self.assertEqual(resolved, 1)
        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(len(self.webhooks), 2)
        self.assertEqual(self.webhooks[1]["payload"]["event"], "resolved")
        self.assertTrue(self.webhooks[1]["payload"]["is_resolved"])
        self.assertTrue(
            any("[Aegis] RESOLVED" in message.subject for message in mail.outbox)
        )
        self.assertEqual(
            AlertDelivery.objects.filter(alert=alert, event="resolved").count(), 3
        )

        # Resolving again or updating the already-resolved alert sends nothing.
        with (
            patch(
                "apps.workspaces.services.urllib.request.urlopen",
                side_effect=self.webhook_side_effect,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.assertEqual(
                resolve_alerts(
                    workspace=self.workspace,
                    source_type="paper_strategy_link",
                    source_id="link-1",
                ),
                0,
            )
            resolve_alert(alert=Alert.objects.get(pk=alert.pk))
        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(len(self.webhooks), 2)

    def test_webhook_failure_is_recorded_and_does_not_block_email(self):
        update_notification_settings(
            workspace=self.workspace,
            webhook_url="https://hooks.example.test/fail",
            actor=self.owner,
        )
        with (
            patch(
                "apps.workspaces.services.urllib.request.urlopen",
                side_effect=RuntimeError("connection refused"),
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.RISK_LIMIT,
                summary="Risk block",
                source_type="paper_order",
                source_id="order-1",
            )
        self.assertEqual(len(mail.outbox), 2)
        webhook = AlertDelivery.objects.get(
            alert=alert, channel=AlertDelivery.Channel.WEBHOOK
        )
        self.assertEqual(webhook.status, AlertDelivery.Status.FAILED)
        self.assertIn("connection refused", webhook.error)
        self.assertEqual(
            AlertDelivery.objects.filter(
                alert=alert, channel=AlertDelivery.Channel.EMAIL, status="sent"
            ).count(),
            2,
        )

    def test_manual_resolve_view_triggers_resolve_notice(self):
        with self.captureOnCommitCallbacks(execute=True):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="Link failed",
                source_type="paper_strategy_link",
                source_id="link-2",
            )
        self.assertEqual(len(mail.outbox), 2)
        mail.outbox.clear()
        self.client.force_authenticate(user=self.member)
        url = reverse(
            "workspace-alert-resolve",
            kwargs={"workspace_id": self.workspace.id, "alert_id": alert.id},
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_resolved"])
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(all("[Aegis] RESOLVED" in message.subject for message in mail.outbox))

    def test_alert_delivery_rows_are_unique_per_event_and_recipient(self):
        with self.captureOnCommitCallbacks(execute=True):
            alert = raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="Link failed",
                source_type="paper_strategy_link",
                source_id="link-3",
            )
            raise_alert(
                workspace=self.workspace,
                kind=Alert.Kind.LINK_FAILURE,
                summary="Link failed again",
                source_type="paper_strategy_link",
                source_id="link-3",
            )
        recipients = list(
            AlertDelivery.objects.filter(alert=alert).values_list(
                "channel", "event", "recipient"
            )
        )
        self.assertEqual(len(recipients), len(set(recipients)))
        self.assertEqual(len(recipients), 2)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class NotificationSettingsApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()

    def url(self, workspace=None):
        return reverse(
            "workspace-notifications",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def test_read_defaults_and_update_permissions_and_audit(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["email_enabled"])
        self.assertEqual(response.data["webhook_url"], "")

        denied = self.client.patch(
            self.url(), {"email_enabled": False}, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.member)
        bad = self.client.patch(
            self.url(), {"webhook_url": "ftp://hooks.example.test"}, format="json"
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("webhook_url", bad.data)
        empty = self.client.patch(self.url(), {}, format="json")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)

        updated = self.client.patch(
            self.url(),
            {
                "email_enabled": False,
                "webhook_url": " https://hooks.example.test/alerts ",
            },
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertFalse(updated.data["email_enabled"])
        self.assertEqual(
            updated.data["webhook_url"], "https://hooks.example.test/alerts"
        )
        from apps.workspaces.models import AuditLog

        entry = AuditLog.objects.get(
            workspace=self.workspace, action="workspace.notifications_updated"
        )
        self.assertEqual(entry.actor, self.member)
        self.assertFalse(entry.metadata["email_enabled"])
        self.assertTrue(entry.metadata["webhook_configured"])

    def test_non_member_gets_404(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(self.url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(
                self.url(), {"email_enabled": False}, format="json"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
