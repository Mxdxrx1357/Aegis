"""Tests for workspace alert email and webhook delivery."""

import json
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Alert, AlertDelivery, AuditLog, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    process_due_alert_deliveries,
    queue_alert_deliveries,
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
        self.assertEqual(webhook.status, AlertDelivery.Status.RETRYING)
        self.assertEqual(webhook.attempt_count, 1)
        self.assertIsNotNone(webhook.next_attempt_at)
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


class FakeWebhookOk:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ALERT_RETRY_BASE_SECONDS=10,
    ALERT_RETRY_MAX_SECONDS=60,
    ALERT_DELIVERY_MAX_ATTEMPTS=2,
)
class AlertDeliveryReliabilityTests(TestCase):
    def setUp(self):
        mail.outbox.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.base = datetime(2026, 6, 1, 12, 0, tzinfo=dt_timezone.utc)

    def test_failed_delivery_retries_with_backoff_then_succeeds(self):
        update_notification_settings(
            workspace=self.workspace,
            email_enabled=True,
            webhook_url="",
            actor=self.owner,
        )
        alert = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed",
            source_type="paper_strategy_link",
            source_id="retry-1",
        )
        with patch(
            "apps.workspaces.services.send_mail",
            side_effect=RuntimeError("smtp down"),
        ):
            queue_alert_deliveries(alert.pk, "opened", now=self.base)
        delivery = AlertDelivery.objects.get(alert=alert)
        self.assertEqual(delivery.status, AlertDelivery.Status.RETRYING)
        self.assertEqual(delivery.attempt_count, 1)
        self.assertEqual(
            delivery.next_attempt_at, self.base + timedelta(seconds=10)
        )
        self.assertIn("smtp down", delivery.error)

        self.assertEqual(
            process_due_alert_deliveries(now=self.base + timedelta(seconds=5)),
            0,
        )
        with patch("apps.workspaces.services.send_mail", return_value=1) as sender:
            processed = process_due_alert_deliveries(
                now=self.base + timedelta(seconds=11)
            )
        self.assertEqual(processed, 1)
        self.assertEqual(sender.call_count, 1)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, AlertDelivery.Status.SENT)
        self.assertEqual(delivery.attempt_count, 2)
        self.assertEqual(delivery.error, "")
        self.assertIsNone(delivery.next_attempt_at)
        self.assertEqual(delivery.sent_at, self.base + timedelta(seconds=11))

    def test_delivery_marks_failed_after_max_attempts(self):
        update_notification_settings(
            workspace=self.workspace,
            email_enabled=True,
            webhook_url="",
            actor=self.owner,
        )
        alert = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed",
            source_type="paper_strategy_link",
            source_id="retry-2",
        )
        with patch(
            "apps.workspaces.services.send_mail",
            side_effect=RuntimeError("smtp down"),
        ):
            queue_alert_deliveries(alert.pk, "opened", now=self.base)
            process_due_alert_deliveries(now=self.base + timedelta(seconds=11))
        delivery = AlertDelivery.objects.get(alert=alert)
        self.assertEqual(delivery.status, AlertDelivery.Status.FAILED)
        self.assertEqual(delivery.attempt_count, 2)
        self.assertIsNone(delivery.next_attempt_at)

    def test_quiet_hours_defer_warning_but_critical_bypasses(self):
        update_notification_settings(
            workspace=self.workspace,
            email_enabled=True,
            webhook_url="",
            quiet_hours_start="22:00",
            quiet_hours_end="23:00",
            actor=self.owner,
        )
        quiet_now = datetime(2026, 6, 1, 22, 30, tzinfo=dt_timezone.utc)
        warning = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.DATA_QUALITY,
            summary="Stale data",
            source_type="instrument",
            source_id="i-1",
        )
        queue_alert_deliveries(warning.pk, "opened", now=quiet_now)
        deferred = AlertDelivery.objects.get(alert=warning)
        self.assertEqual(deferred.status, AlertDelivery.Status.DEFERRED)
        self.assertEqual(
            deferred.next_attempt_at,
            datetime(2026, 6, 1, 23, 0, tzinfo=dt_timezone.utc),
        )
        self.assertEqual(len(mail.outbox), 0)

        critical = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary="Account paused",
            source_type="paper_account",
            source_id="a-1",
        )
        queue_alert_deliveries(critical.pk, "opened", now=quiet_now)
        sent = AlertDelivery.objects.get(alert=critical)
        self.assertEqual(sent.status, AlertDelivery.Status.SENT)
        self.assertEqual(len(mail.outbox), 1)

        process_due_alert_deliveries(now=quiet_now + timedelta(minutes=30))
        deferred.refresh_from_db()
        self.assertEqual(deferred.status, AlertDelivery.Status.SENT)
        self.assertEqual(len(mail.outbox), 2)

    def test_severity_routing_filters_low_severity_alerts(self):
        update_notification_settings(
            workspace=self.workspace,
            email_enabled=False,
            webhook_url="https://hooks.example.test/critical",
            webhook_min_severity="critical",
            email_min_severity="critical",
            actor=self.owner,
        )
        warning = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.RISK_LIMIT,
            summary="Risk block",
            source_type="paper_order",
            source_id="o-1",
        )
        with patch(
            "apps.workspaces.services.urllib.request.urlopen",
            return_value=FakeWebhookOk(),
        ) as urlopen:
            created = queue_alert_deliveries(
                warning.pk, "opened", now=self.base
            )
        self.assertEqual(created, 0)
        self.assertEqual(urlopen.call_count, 0)

        critical = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary="Safety pause",
            source_type="paper_account",
            source_id="a-2",
        )
        with patch(
            "apps.workspaces.services.urllib.request.urlopen",
            return_value=FakeWebhookOk(),
        ) as urlopen:
            created = queue_alert_deliveries(
                critical.pk, "opened", now=self.base
            )
        self.assertEqual(created, 1)
        self.assertEqual(urlopen.call_count, 1)
        delivery = AlertDelivery.objects.get(alert=critical)
        self.assertEqual(delivery.status, AlertDelivery.Status.SENT)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ALERT_DELIVERY_MAX_ATTEMPTS=1,
)
class AlertDeliveryApiTests(TestCase):
    def setUp(self):
        mail.outbox.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.client = APIClient()

    def settings_url(self):
        return reverse(
            "workspace-notifications",
            kwargs={"workspace_id": self.workspace.id},
        )

    def test_settings_update_quiet_hours_severity_and_test_send(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.patch(
            self.settings_url(),
            {
                "email_enabled": True,
                "webhook_url": "",
                "quiet_hours_start": "22:00",
                "quiet_hours_end": "23:00",
                "email_min_severity": "warning",
                "webhook_min_severity": "critical",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["quiet_hours_start"], "22:00")
        self.assertEqual(response.data["email_min_severity"], "warning")
        self.assertEqual(response.data["webhook_min_severity"], "critical")

        bad = self.client.patch(
            self.settings_url(),
            {"quiet_hours_start": "22:00", "quiet_hours_end": "22:00"},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quiet_hours", bad.data)

        test_url = reverse(
            "workspace-notification-test",
            kwargs={"workspace_id": self.workspace.id},
        )
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(
            self.client.post(test_url).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.member)
        sent = self.client.post(test_url)
        self.assertEqual(sent.status_code, status.HTTP_200_OK)
        self.assertEqual(len(sent.data["deliveries"]), 1)
        self.assertEqual(sent.data["deliveries"][0]["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.notification_test_sent"
            ).exists()
        )

        # A test send needs at least one enabled channel.
        self.client.patch(
            self.settings_url(),
            {"email_enabled": False, "webhook_url": ""},
            format="json",
        )
        no_channel = self.client.post(test_url)
        self.assertEqual(no_channel.status_code, status.HTTP_400_BAD_REQUEST)

    def test_failed_delivery_view_lists_attempts_and_checks_membership(self):
        alert = Alert.objects.create(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed",
            source_type="paper_strategy_link",
            source_id="failed-1",
        )
        with patch(
            "apps.workspaces.services.send_mail",
            side_effect=RuntimeError("smtp down"),
        ):
            queue_alert_deliveries(alert.pk, "opened")
        url = reverse(
            "workspace-notification-deliveries",
            kwargs={"workspace_id": self.workspace.id},
        )
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        item = response.data[0]
        self.assertEqual(item["status"], "failed")
        self.assertEqual(item["attempt_count"], 1)
        self.assertEqual(item["alert_kind"], "link_failure")
        self.assertIn("smtp down", item["error"])
        self.assertEqual(self.client.get(url, {"status": "sent"}).data, [])
        self.assertEqual(len(self.client.get(url, {"status": "all"}).data), 1)
        self.assertEqual(
            self.client.get(url, {"status": "bad"}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(url).status_code, status.HTTP_404_NOT_FOUND
        )
