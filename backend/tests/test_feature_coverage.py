"""Focused tests for desktop backup, sessions, strategy approval, and audit filters."""

import os
import sqlite3
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings
from django.test.client import Client
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.models import StrategyVersion
from apps.strategies.services import (
    add_strategy_version,
    build_version_diff,
    create_strategy,
    request_version_live_approval,
    approve_version_live_approval,
)
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace, record_audit_event
from desktop_backup import backup_database, required_migrations, restore_database


def make_user(email):
    return User.objects.create_user(email=email)


class ActiveSessionApiTests(TestCase):
    def setUp(self):
        self.user = make_user("session@example.com")
        self.client = Client()

    def test_login_creates_a_listable_current_session(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"email": "session@example.com", "password": "Vault-9-River-2026!"},
            content_type="application/json",
        )
        # Password default from create_user is unusable; set one.
        self.user.set_password("Vault-9-River-2026!")
        self.user.save()
        response = self.client.post(
            reverse("accounts:login"),
            {"email": "session@example.com", "password": "Vault-9-River-2026!"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        listed = self.client.get(reverse("accounts:sessions"))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)
        self.assertTrue(listed.json()[0]["is_current"])

    def test_revoke_other_sessions_removes_them(self):
        self.user.set_password("Vault-9-River-2026!")
        self.user.save()
        second = Client()
        self.client.post(
            reverse("accounts:login"),
            {"email": "session@example.com", "password": "Vault-9-River-2026!"},
            content_type="application/json",
        )
        second.post(
            reverse("accounts:login"),
            {"email": "session@example.com", "password": "Vault-9-River-2026!"},
            content_type="application/json",
        )
        listed_before = self.client.get(reverse("accounts:sessions")).json()
        self.assertGreaterEqual(len(listed_before), 1)

        response = self.client.post(reverse("accounts:sessions-revoke-others"))
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.json()["revoked"], 1)


class StrategyVersionFeatureTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.approver = make_user("approver@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(
            workspace=self.workspace,
            user=self.approver,
            role=Membership.Role.ADMIN,
        )
        self.strategy = create_strategy(
            workspace=self.workspace,
            name="Momentum",
            description="Trend",
            created_by=self.owner,
        )
        self.version_one = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1]\n",
            parameters={"fast": 5},
            created_by=self.owner,
        )
        self.version_two = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [2]\n",
            parameters={"fast": 10},
            created_by=self.owner,
        )

    def test_version_diff_reports_changes(self):
        diff = build_version_diff(self.version_two, self.version_one)
        self.assertIn("+", diff["code_diff"])
        self.assertTrue(diff["code_changed"])
        self.assertTrue(diff["parameters_changed"])

    def test_version_live_approval_requires_second_person(self):
        approval = request_version_live_approval(
            self.version_two, actor=self.owner
        )
        self.assertEqual(approval.status, "pending")
        with self.assertRaises(Exception):
            approve_version_live_approval(
                self.version_two, actor=self.owner, confirm_review=True
            )
        approved = approve_version_live_approval(
            self.version_two, actor=self.approver, confirm_review=True
        )
        self.assertEqual(approved.status, "approved")


class AuditFilterTests(TestCase):
    def setUp(self):
        self.user = make_user("audit@example.com")
        self.workspace = create_workspace(name="Audit Desk", owner=self.user)
        record_audit_event(
            workspace=self.workspace,
            action="broker.order_placed",
            actor=self.user,
            target_type="broker_order",
            target_id="order-1",
            metadata={"symbol": "AAPL"},
        )
        record_audit_event(
            workspace=self.workspace,
            action="strategy.version_added",
            actor=self.user,
            target_type="strategy_version",
            target_id="version-1",
            metadata={"version": 1},
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_audit_filters_by_action_and_search(self):
        url = reverse("workspace-audit", kwargs={"workspace_id": self.workspace.id})
        response = self.client.get(url, {"action": "broker.order_placed"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        response = self.client.get(url, {"q": "AAPL"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)


class DesktopBackupTests(TestCase):
    def test_backup_and_restore_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.sqlite3"
            backup = Path(tmp) / "backup.sqlite3"
            restored = Path(tmp) / "restored.sqlite3"
            conn = sqlite3.connect(str(source))
            conn.execute("create table demo (value text)")
            conn.execute("insert into demo values ('ok')")
            conn.commit()
            conn.close()

            os.environ["AEGIS_DB_PATH"] = str(source)
            try:
                backup_database(backup)
            finally:
                os.environ.pop("AEGIS_DB_PATH", None)
            self.assertTrue(backup.is_file())

            restore_database(backup, restored)
            check = sqlite3.connect(str(restored))
            try:
                value = check.execute("select value from demo").fetchone()[0]
            finally:
                check.close()
            self.assertEqual(value, "ok")

    def test_verify_backup_restore_drill(self):
        from desktop_backup import verify_backup

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.sqlite3"
            backup = Path(tmp) / "backup.sqlite3.enc"
            conn = sqlite3.connect(str(source))
            conn.execute("create table demo (value text)")
            conn.execute("insert into demo values ('drill')")
            conn.commit()
            conn.close()
            os.environ["AEGIS_DB_PATH"] = str(source)
            try:
                backup_database(backup, encrypt=True, password="secret")
                result = verify_backup(backup, password="secret")
            finally:
                os.environ.pop("AEGIS_DB_PATH", None)
            self.assertTrue(result["ok"])
            self.assertTrue(result["encrypted"])

    def test_required_migrations_are_present(self):
        self.assertEqual(required_migrations()["accounts"], "0004_alter_usersession_revoked_reason.py")


class BackupRestoreDrillTests(TestCase):
    def test_restore_drill_creates_and_deserializes_backup(self):
        from apps.accounts.models import User
        from apps.workspaces.services import run_backup_restore_drill

        User.objects.create_user(email="drill@example.com", password="pass12345")
        result = run_backup_restore_drill()
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["objects"], 1)
