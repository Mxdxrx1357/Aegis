"""Tests for the read-only live-trading readiness preflight."""

import json
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.brokers.models import BrokerConnection, BrokerReconciliationReport
from apps.brokers.preflight import run_live_trading_preflight
from apps.brokers.services import (
    create_broker_connection,
    verify_broker_connection,
)
from apps.workspaces.models import WorkspacePortfolioLimits
from apps.workspaces.services import create_workspace

READY_SETTINGS = dict(
    ALLOW_LIVE_TRADING=True,
    BROKER_LIVE_DRY_RUN=False,
    BROKER_ENCRYPTION_KEY="preflight-test-key",
    BROKER_REQUIRE_LIVE_APPROVAL=True,
    STRATEGY_REQUIRE_LIVE_APPROVAL=True,
)


class LiveTradingPreflightTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@preflight.test")
        self.workspace = create_workspace(name="Preflight Desk", owner=self.owner)
        WorkspacePortfolioLimits.objects.create(
            workspace=self.workspace, max_daily_loss=Decimal("100")
        )

    def make_live_connection(self, *, verify=True, reconcile=True, name="Live", key="preflight-test-key"):
        with override_settings(
            ALLOW_LIVE_TRADING=True,
            BROKER_REQUIRE_LIVE_APPROVAL=False,
            BROKER_ENCRYPTION_KEY=key,
        ):
            connection = create_broker_connection(
                workspace=self.workspace,
                name=name,
                provider=BrokerConnection.PROVIDER_SIMULATED,
                mode=BrokerConnection.MODE_LIVE,
                credentials={
                    "starting_cash": "1000",
                    "api_secret": "top-secret-marker",
                },
                actor=self.owner,
            )
            if verify:
                verify_broker_connection(connection, actor=self.owner)
        if reconcile:
            BrokerReconciliationReport.objects.create(
                connection=connection,
                status=BrokerReconciliationReport.STATUS_OK,
            )
        connection.refresh_from_db()
        return connection

    @override_settings(
        ALLOW_LIVE_TRADING=False,
        BROKER_LIVE_DRY_RUN=False,
        BROKER_ENCRYPTION_KEY="",
        BROKER_ENCRYPTION_KEYS="",
        BROKER_REQUIRE_LIVE_APPROVAL=True,
        STRATEGY_REQUIRE_LIVE_APPROVAL=True,
    )
    def test_default_configuration_is_paper_only_and_not_ready(self):
        report = run_live_trading_preflight()
        self.assertFalse(report["ready"])
        self.assertTrue(report["paper_only"])
        self.assertFalse(report["server_ready"])
        checks = {item["key"]: item["ok"] for item in report["checks"]}
        self.assertFalse(checks["live_trading_enabled"])
        self.assertFalse(checks["broker_encryption_key_set"])
        self.assertTrue(checks["broker_live_dry_run_off"])
        self.assertTrue(checks["live_approval_required"])
        self.assertTrue(checks["strategy_live_approval_required"])
        self.assertEqual(report["connections_checked"], 0)

    @override_settings(**READY_SETTINGS)
    def test_server_settings_alone_are_not_ready_without_a_live_connection(self):
        report = run_live_trading_preflight()
        self.assertTrue(report["server_ready"])
        self.assertFalse(report["ready"])
        self.assertEqual(report["connections_checked"], 0)
        self.assertEqual(report["connections_ready"], 0)

    @override_settings(**READY_SETTINGS)
    def test_approved_connected_reconciled_connection_is_ready(self):
        connection = self.make_live_connection()
        report = run_live_trading_preflight()
        self.assertTrue(report["ready"], report)
        self.assertTrue(report["server_ready"])
        self.assertEqual(report["connections_checked"], 1)
        self.assertEqual(report["connections_ready"], 1)
        item = report["connections"][0]
        self.assertEqual(item["id"], str(connection.pk))
        self.assertTrue(item["ready"])
        self.assertEqual(item["failed_checks"], [])
        keys = {check["key"]: check["ok"] for check in item["checks"]}
        self.assertTrue(keys["credentials_decryptable"])
        self.assertTrue(keys["live_approval_approved"])

    @override_settings(**READY_SETTINGS)
    def test_unverified_unreconciled_connection_lists_failed_checks(self):
        self.make_live_connection(verify=False, reconcile=False)
        report = run_live_trading_preflight()
        self.assertFalse(report["ready"])
        self.assertEqual(report["connections_checked"], 1)
        self.assertEqual(report["connections_ready"], 0)
        failed = set(report["connections"][0]["failed_checks"])
        self.assertIn("connection_connected", failed)
        self.assertIn("reconciliation_clean", failed)

    def test_connection_encrypted_with_another_key_is_flagged(self):
        self.make_live_connection(key="old-key")
        settings_override = dict(READY_SETTINGS)
        settings_override["BROKER_ENCRYPTION_KEY"] = "new-key"
        with override_settings(**settings_override):
            report = run_live_trading_preflight()
        self.assertFalse(report["ready"])
        self.assertIn(
            "credentials_decryptable", report["connections"][0]["failed_checks"]
        )

    @override_settings(**READY_SETTINGS)
    def test_json_command_output_never_contains_credentials(self):
        connection = self.make_live_connection()
        out = StringIO()
        call_command("live_trading_preflight", "--json", stdout=out)
        text = out.getvalue()
        payload = json.loads(text)
        self.assertTrue(payload["ready"])
        self.assertNotIn("top-secret-marker", text)
        self.assertNotIn(connection.encrypted_credentials, text)
        self.assertNotIn("preflight-test-key", text)

    @override_settings(
        ALLOW_LIVE_TRADING=False,
        BROKER_ENCRYPTION_KEY="",
        BROKER_ENCRYPTION_KEYS="",
    )
    def test_text_command_reports_status_and_strict_fails_when_not_ready(self):
        out = StringIO()
        call_command("live_trading_preflight", stdout=out)
        text = out.getvalue()
        self.assertIn("Live trading readiness preflight (read-only)", text)
        self.assertIn("[FAIL] live_trading_enabled", text)
        self.assertIn("Ready for live trading: no (paper-only default is active)", text)
        with self.assertRaises(CommandError):
            call_command("live_trading_preflight", "--strict", stdout=StringIO())

    @override_settings(**READY_SETTINGS)
    def test_strict_command_succeeds_when_ready(self):
        self.make_live_connection()
        out = StringIO()
        call_command("live_trading_preflight", "--strict", stdout=out)
        self.assertIn("Ready for live trading: yes", out.getvalue())

    @override_settings(
        ALLOW_LIVE_TRADING=True,
        BROKER_LIVE_DRY_RUN=True,
        BROKER_ENCRYPTION_KEY="preflight-test-key",
        BROKER_REQUIRE_LIVE_APPROVAL=False,
        STRATEGY_REQUIRE_LIVE_APPROVAL=False,
    )
    def test_dry_run_and_optional_safety_gates_are_reported_not_ready(self):
        report = run_live_trading_preflight()
        checks = {item["key"]: item["ok"] for item in report["checks"]}
        self.assertFalse(checks["broker_live_dry_run_off"])
        self.assertFalse(checks["live_approval_required"])
        self.assertFalse(checks["strategy_live_approval_required"])
        self.assertFalse(report["ready"])