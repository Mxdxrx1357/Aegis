"""Tests for SSO domain discovery and API token expiry reminders."""

from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.services import discover_workspace_sso
from apps.workspaces.models import (
    ApiToken,
    AuditLog,
    Membership,
    WorkspaceSSOSettings,
)
from apps.workspaces.services import (
    create_api_token,
    create_workspace,
    send_api_token_expiry_reminders,
    update_api_token_expiry,
)


class SSODiscoveryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Acme Desk", owner=self.owner)
        self.client = APIClient()

    def test_discovery_finds_active_workspace_provider_for_email_domain(self):
        WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="microsoft",
            domain="acme.com",
            client_id="client-123",
            tenant_id="tenant-456",
        )
        other_owner = User.objects.create_user(email="other@example.com")
        inactive = create_workspace(name="Old Desk", owner=other_owner)
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        WorkspaceSSOSettings.objects.create(
            workspace=inactive, provider="microsoft", domain="acme.com"
        )
        no_sso = create_workspace(name="No SSO", owner=other_owner)
        WorkspaceSSOSettings.objects.create(
            workspace=no_sso, provider="none", domain="acme.com"
        )

        response = self.client.get(
            "/api/v1/auth/sso/discover/?email=Alice@Acme.com"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["domain"], "acme.com")
        self.assertEqual(len(payload["matches"]), 1)
        match = payload["matches"][0]
        self.assertEqual(match["workspace_id"], str(self.workspace.id))
        self.assertEqual(match["workspace_name"], "Acme Desk")
        self.assertEqual(match["workspace_slug"], self.workspace.slug)
        self.assertEqual(match["provider"], "microsoft")
        self.assertEqual(match["client_id"], "")

    def test_discovery_by_domain_returns_google_client_id(self):
        WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="google",
            domain="acme.com",
            client_id="google-public-client",
        )
        result = discover_workspace_sso(domain="@Acme.com")
        self.assertEqual(result["domain"], "acme.com")
        self.assertEqual(result["matches"][0]["provider"], "google")
        self.assertEqual(
            result["matches"][0]["client_id"], "google-public-client"
        )

    def test_discovery_returns_empty_matches_for_unknown_domain(self):
        response = self.client.get(
            "/api/v1/auth/sso/discover/?email=user@unknown.test"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matches"], [])

    def test_discovery_rejects_missing_or_invalid_input(self):
        self.assertEqual(
            self.client.get("/api/v1/auth/sso/discover/").status_code, 400
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/auth/sso/discover/?email=not-an-email"
            ).status_code,
            400,
        )


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    API_TOKEN_EXPIRY_REMINDER_DAYS=7,
)
class ApiTokenExpiryReminderTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.admin = User.objects.create_user(email="admin@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.inactive_owner = User.objects.create_user(
            email="inactive@example.com", is_active=False
        )
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        Membership.objects.create(
            workspace=self.workspace, user=self.admin, role=Membership.Role.ADMIN
        )
        Membership.objects.create(
            workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER
        )
        Membership.objects.create(
            workspace=self.workspace,
            user=self.inactive_owner,
            role=Membership.Role.OWNER,
        )
        mail.outbox = []

    def test_reminder_emails_only_owners_once_and_marks_token(self):
        token, _ = create_api_token(
            workspace=self.workspace,
            name="CI deploy",
            actor=self.owner,
            expires_at=timezone.now() + timedelta(days=3),
        )
        sent = send_api_token_expiry_reminders()
        self.assertEqual(sent, 1)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["owner@example.com"])
        self.assertIn("CI deploy", message.subject)
        self.assertIn("Expires at:", message.body)
        token.refresh_from_db()
        self.assertIsNotNone(token.expiry_reminder_sent_at)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="api_token.expiry_reminder_sent"
            ).exists()
        )
        self.assertEqual(send_api_token_expiry_reminders(), 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_reminder_skips_tokens_outside_window_or_not_expiring(self):
        now = timezone.now()
        create_api_token(
            workspace=self.workspace,
            name="Far",
            expires_at=now + timedelta(days=30),
        )
        create_api_token(
            workspace=self.workspace,
            name="Never",
            expires_at=None,
        )
        revoked, _ = create_api_token(
            workspace=self.workspace,
            name="Revoked",
            expires_at=now + timedelta(days=2),
        )
        revoked.revoked_at = now
        revoked.save(update_fields=["revoked_at"])
        self.assertEqual(send_api_token_expiry_reminders(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_extending_expiry_resets_reminder_flag(self):
        token, _ = create_api_token(
            workspace=self.workspace,
            name="Deploy",
            actor=self.owner,
            expires_at=timezone.now() + timedelta(days=2),
        )
        self.assertEqual(send_api_token_expiry_reminders(), 1)
        token.refresh_from_db()
        self.assertIsNotNone(token.expiry_reminder_sent_at)

        new_expiry = timezone.now() + timedelta(days=3)
        update_api_token_expiry(
            token=token, expires_at=new_expiry, actor=self.owner
        )
        token.refresh_from_db()
        self.assertIsNone(token.expiry_reminder_sent_at)
        self.assertEqual(send_api_token_expiry_reminders(), 1)
        self.assertEqual(len(mail.outbox), 2)

    def test_reminder_can_be_disabled_with_zero_days(self):
        create_api_token(
            workspace=self.workspace,
            name="Deploy",
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.assertEqual(send_api_token_expiry_reminders(window_days=0), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_token_can_be_marked_for_reminder_on_creation_response(self):
        client = APIClient()
        client.force_login(self.owner)
        response = client.post(
            f"/api/v1/workspaces/{self.workspace.id}/api-tokens/",
            {
                "name": "API",
                "expires_at": (
                    timezone.now() + timedelta(days=1)
                ).isoformat(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["expiry_reminder_sent_at"])
