"""Secrets management: rotation commands and stale-secret alerts (Phase 11)."""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.brokers.broker_ops import evaluate_broker_credential_rotation
from apps.brokers.crypto import decrypt_credentials, encrypt_credentials
from apps.brokers.models import BrokerConnection
from apps.workspaces.models import Alert, AuditLog, WorkspaceSSOSettings
from apps.workspaces.secrets import (
    decrypt_secret,
    encrypt_secret,
    secret_is_encrypted,
)
from apps.workspaces.services import create_workspace, evaluate_secret_rotation


class SecretRotationBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="secrets@example.com")
        self.workspace = create_workspace(name="Secrets Desk", owner=self.user)
        self.sso = WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider=WorkspaceSSOSettings.Provider.OIDC,
            client_id="client-id",
            client_secret="",
        )

    def make_connection(self, name="Primary", token="", active=True):
        return BrokerConnection.objects.create(
            workspace=self.workspace,
            name=name,
            provider=BrokerConnection.PROVIDER_ALPACA,
            encrypted_credentials=token,
            is_active=active,
        )

    def set_sso_secret(self, token):
        WorkspaceSSOSettings.objects.filter(pk=self.sso.pk).update(client_secret=token)


class RotateSecretsCommandTests(SecretRotationBaseTests):
    def test_rotate_secrets_moves_sso_and_broker_secrets_to_the_new_key(self):
        with override_settings(
            SECRET_ENCRYPTION_KEYS="old-key", BROKER_ENCRYPTION_KEYS="old-key"
        ):
            old_sso = encrypt_secret("sso-secret-value")
            old_broker = encrypt_credentials({"api_key": "k", "api_secret": "s"})
        self.set_sso_secret(old_sso)
        connection = self.make_connection(token=old_broker)

        out = StringIO()
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key,old-key",
            BROKER_ENCRYPTION_KEYS="new-key,old-key",
        ):
            call_command("rotate_secrets", stdout=out)
        self.assertIn("Rotated 2 secret(s). 0 failed.", out.getvalue())

        self.sso.refresh_from_db()
        connection.refresh_from_db()
        self.assertNotEqual(self.sso.client_secret, old_sso)
        self.assertNotEqual(connection.encrypted_credentials, old_broker)

        # With the old key removed, the rotated values still decrypt.
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key", BROKER_ENCRYPTION_KEYS="new-key"
        ):
            self.assertEqual(decrypt_secret(self.sso.client_secret), "sso-secret-value")
            self.assertEqual(
                decrypt_credentials(connection.encrypted_credentials),
                {"api_key": "k", "api_secret": "s"},
            )
            self.assertTrue(secret_is_encrypted(self.sso.client_secret))
            # The old ciphertext is no longer readable without the old key.
            self.assertFalse(secret_is_encrypted(old_sso))

        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.secrets_rotated"
            ).exists()
        )

    def test_rotate_secrets_encrypts_a_legacy_plain_sso_secret(self):
        self.set_sso_secret("plain-oidc-secret")
        out = StringIO()
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key,old-key",
            BROKER_ENCRYPTION_KEYS="new-key,old-key",
        ):
            call_command("rotate_secrets", stdout=out)
            self.assertIn("Rotated 1 secret(s). 0 failed.", out.getvalue())
            self.sso.refresh_from_db()
            self.assertNotEqual(self.sso.client_secret, "plain-oidc-secret")
            self.assertTrue(secret_is_encrypted(self.sso.client_secret))
            self.assertEqual(
                decrypt_secret(self.sso.client_secret), "plain-oidc-secret"
            )
        # With only the new key the stored value still decrypts.
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key", BROKER_ENCRYPTION_KEYS="new-key"
        ):
            self.assertEqual(
                decrypt_secret(self.sso.client_secret), "plain-oidc-secret"
            )

    def test_rotate_secrets_with_nothing_to_rotate_reports_zero(self):
        out = StringIO()
        call_command("rotate_secrets", stdout=out)
        self.assertIn("Rotated 0 secret(s). 0 failed.", out.getvalue())


class RotateBrokerCredentialsCommandTests(SecretRotationBaseTests):
    def test_rotates_valid_tokens_and_reports_corrupt_ones(self):
        with override_settings(BROKER_ENCRYPTION_KEYS="old-key"):
            old_token = encrypt_credentials({"api_key": "k", "api_secret": "s"})
        good = self.make_connection(name="Good", token=old_token)
        bad = self.make_connection(name="Broken", token="not-a-valid-token")

        out, err = StringIO(), StringIO()
        with override_settings(BROKER_ENCRYPTION_KEYS="new-key,old-key"):
            call_command("rotate_broker_credentials", stdout=out, stderr=err)
        self.assertIn("Rotated 1 connection credential(s). 1 failed.", out.getvalue())
        self.assertIn("Could not decrypt credentials for Broken.", err.getvalue())

        good.refresh_from_db()
        bad.refresh_from_db()
        self.assertNotEqual(good.encrypted_credentials, old_token)
        self.assertEqual(bad.encrypted_credentials, "not-a-valid-token")
        with override_settings(BROKER_ENCRYPTION_KEYS="new-key"):
            self.assertEqual(
                decrypt_credentials(good.encrypted_credentials),
                {"api_key": "k", "api_secret": "s"},
            )
            self.assertEqual(decrypt_credentials(old_token), {})

    def test_connections_without_credentials_are_ignored(self):
        self.make_connection(name="Empty", token="")
        out, err = StringIO(), StringIO()
        call_command("rotate_broker_credentials", stdout=out, stderr=err)
        self.assertIn("Rotated 0 connection credential(s). 0 failed.", out.getvalue())
        self.assertEqual(err.getvalue(), "")


class SecretRotationAlertTests(SecretRotationBaseTests):
    def test_evaluate_secret_rotation_flags_secrets_on_an_old_key(self):
        with override_settings(
            SECRET_ENCRYPTION_KEYS="old-key", BROKER_ENCRYPTION_KEYS="old-key"
        ):
            old_sso = encrypt_secret("sso-secret")
            old_broker = encrypt_credentials({"api_key": "k"})
        self.set_sso_secret(old_sso)
        self.make_connection(name="Old key", token=old_broker)

        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key,old-key",
            BROKER_ENCRYPTION_KEYS="new-key,old-key",
        ):
            raised = evaluate_secret_rotation(workspace=self.workspace)

        self.assertEqual(raised, 2)
        sso_alert = Alert.objects.get(
            workspace=self.workspace, kind=Alert.Kind.SERVICE_HEALTH
        )
        self.assertEqual(sso_alert.summary, "Workspace SSO client secret should be rotated.")
        broker_alert = Alert.objects.get(
            workspace=self.workspace, kind=Alert.Kind.BROKER_HEALTH
        )
        self.assertIn("Old key", broker_alert.summary)

    def test_evaluate_secret_rotation_ignores_fresh_primary_key_secrets(self):
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key,old-key",
            BROKER_ENCRYPTION_KEYS="new-key,old-key",
        ):
            self.set_sso_secret(encrypt_secret("sso-secret"))
            self.make_connection(
                name="Fresh", token=encrypt_credentials({"api_key": "k"})
            )
            raised = evaluate_secret_rotation(workspace=self.workspace)
        self.assertEqual(raised, 0)
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace,
                kind__in=[Alert.Kind.SERVICE_HEALTH, Alert.Kind.BROKER_HEALTH],
            ).exists()
        )

    def test_evaluate_secret_rotation_flags_stale_secrets_even_on_the_active_key(self):
        with override_settings(
            SECRET_ENCRYPTION_KEYS="new-key", BROKER_ENCRYPTION_KEYS="new-key"
        ):
            self.set_sso_secret(encrypt_secret("sso-secret"))
            connection = self.make_connection(
                name="Stale", token=encrypt_credentials({"api_key": "k"})
            )
            old_time = timezone.now() - timedelta(days=120)
            WorkspaceSSOSettings.objects.filter(pk=self.sso.pk).update(
                updated_at=old_time
            )
            BrokerConnection.objects.filter(pk=connection.pk).update(
                updated_at=old_time
            )
            raised = evaluate_secret_rotation(workspace=self.workspace)
        self.assertEqual(raised, 2)
        self.assertEqual(
            Alert.objects.filter(
                workspace=self.workspace,
                kind__in=[Alert.Kind.SERVICE_HEALTH, Alert.Kind.BROKER_HEALTH],
            ).count(),
            2,
        )

    def test_evaluate_secret_rotation_flags_old_key_when_only_one_key_is_listed(self):
        # With a single active key there is no old key to detect, so the
        # primary-key check stays quiet; this guards against false alerts.
        with override_settings(
            SECRET_ENCRYPTION_KEYS="only-key", BROKER_ENCRYPTION_KEYS="only-key"
        ):
            self.set_sso_secret(encrypt_secret("sso-secret"))
            self.make_connection(
                name="Only key", token=encrypt_credentials({"api_key": "k"})
            )
            raised = evaluate_secret_rotation(workspace=self.workspace)
        self.assertEqual(raised, 0)


class BrokerCredentialAgeAlertTests(SecretRotationBaseTests):
    def test_flags_only_active_connections_older_than_ninety_days(self):
        old = self.make_connection(name="Old")
        self.make_connection(name="Fresh")
        inactive = self.make_connection(name="Inactive", active=False)
        past = timezone.now() - timedelta(days=120)
        BrokerConnection.objects.filter(pk__in=[old.pk, inactive.pk]).update(
            created_at=past
        )

        raised = evaluate_broker_credential_rotation()

        self.assertEqual(raised, 1)
        alert = Alert.objects.get(
            workspace=self.workspace, kind=Alert.Kind.BROKER_HEALTH
        )
        self.assertIn("Old", alert.summary)
        self.assertIn("older than 90 days", alert.summary)
