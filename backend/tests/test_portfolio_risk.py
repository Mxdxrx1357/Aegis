from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot
from apps.paper_trading.services import create_account
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace
from django.utils import timezone


class PortfolioRiskTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.account = create_account(
            workspace=self.workspace,
            name="Paper Desk",
            initial_cash=Decimal("10000"),
            created_by=self.owner,
        )
        # Two equity snapshots so VaR can be computed.
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=timezone.now().date() - timezone.timedelta(days=1),
            cash=Decimal("10000"),
            positions_value=Decimal("0"),
            equity=Decimal("10000"),
        )
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=timezone.now().date(),
            cash=Decimal("10000"),
            positions_value=Decimal("0"),
            equity=Decimal("9500"),
        )
        self.client = APIClient()

    def risk_url(self):
        return reverse(
            "paper_trading:account-risk",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
            },
        )

    def test_requires_authentication(self):
        response = self.client.get(self.risk_url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_can_read_risk(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.risk_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("var", response.data)
        self.assertIn("stress_loss", response.data)
        self.assertEqual(response.data["var_returns_used"], 1)

    def test_viewer_can_read_risk(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.risk_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_non_member_gets_404(self):
        self.client.force_authenticate(user=self.outsider)
        response = self.client.get(self.risk_url())
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_rejects_bad_confidence(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.risk_url() + "?confidence=1.5")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_workspace_risk_aggregates(self):
        self.client.force_authenticate(user=self.owner)
        url = reverse(
            "paper_trading:portfolio-risk",
            kwargs={"workspace_id": self.workspace.id},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["account_count"], 1)
        self.assertIn("total_equity", response.data)