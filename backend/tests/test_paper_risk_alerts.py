from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot
from apps.paper_trading.services import create_account, evaluate_paper_risk_alerts
from apps.workspaces.models import Alert
from apps.workspaces.services import create_workspace
from apps.accounts.models import User


class PaperRiskAlertTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.account = create_account(
            workspace=self.workspace,
            name="Paper Desk",
            initial_cash=Decimal("10000"),
            created_by=self.owner,
        )
        # A large drop creates a material stress loss.
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=timezone.now().date(),
            cash=Decimal("10000"),
            positions_value=Decimal("0"),
            equity=Decimal("10000"),
        )

    def test_no_alert_when_no_material_risk(self):
        raised = evaluate_paper_risk_alerts()
        self.assertEqual(raised, 0)
        self.assertEqual(Alert.objects.filter(workspace=self.workspace).count(), 0)