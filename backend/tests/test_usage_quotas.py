"""Focused tests for workspace usage quotas."""

from django.test import TestCase

from apps.accounts.models import User
from apps.workspaces.services import (
    create_workspace,
    get_workspace_usage,
    increment_workspace_usage,
    check_workspace_quota,
)
from django.core.exceptions import ValidationError


def make_user(email="owner@example.com"):
    return User.objects.create_user(email=email, password="Vault-9-River-2026!")


class UsageQuotaTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.workspace = create_workspace(name="Desk", owner=self.user)

    def test_increment_and_quota(self):
        usage = get_workspace_usage(self.workspace)
        self.assertEqual(usage.backtests_used, 0)
        increment_workspace_usage(workspace=self.workspace, metric="backtests", amount=2)
        usage.refresh_from_db()
        self.assertEqual(usage.backtests_used, 2)

        usage.backtests_limit = 3
        usage.save(update_fields=["backtests_limit"])
        increment_workspace_usage(workspace=self.workspace, metric="backtests", amount=1)
        usage.refresh_from_db()
        self.assertEqual(usage.backtests_used, 3)

        with self.assertRaises(ValidationError):
            increment_workspace_usage(workspace=self.workspace, metric="backtests", amount=1)

        check_workspace_quota(workspace=self.workspace, metric="paper_orders", amount=1000)
