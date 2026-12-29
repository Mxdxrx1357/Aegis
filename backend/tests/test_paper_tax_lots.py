from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Instrument
from apps.paper_trading.models import PaperAccount, PaperOrder
from apps.paper_trading.services import create_account
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


class PaperTaxLotsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.account = create_account(
            workspace=self.workspace,
            name="Paper Desk",
            initial_cash=Decimal("10000"),
            created_by=self.owner,
        )
        instrument = Instrument.objects.create(
            symbol="AAA", exchange="TEST", market="EQUITY"
        )
        from django.utils import timezone as tz

        filled_at = tz.now()
        # Buy 10 then sell 4.
        buy = PaperOrder.objects.create(
            account=self.account,
            instrument=instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("10"),
            status=PaperOrder.Status.FILLED,
            filled_at=filled_at,
        )
        from apps.paper_trading.models import PaperFill

        PaperFill.objects.create(
            order=buy, quantity=Decimal("10"), price=Decimal("100"), filled_at=tz.now()
        )
        sell = PaperOrder.objects.create(
            account=self.account,
            instrument=instrument,
            side=PaperOrder.Side.SELL,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("4"),
            status=PaperOrder.Status.FILLED,
            filled_at=filled_at,
        )
        PaperFill.objects.create(
            order=sell, quantity=Decimal("4"), price=Decimal("110"), filled_at=tz.now()
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_tax_lots(self):
        url = reverse(
            "paper_trading:account-tax-lots",
            kwargs={"workspace_id": self.workspace.id, "account_id": self.account.id},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["open_lots"]), 1)
        self.assertEqual(response.data["open_lots"][0]["quantity"], Decimal("6.000000000000"))
        self.assertEqual(len(response.data["closed_lots"]), 1)
        self.assertEqual(response.data["total_realized_pnl"], Decimal("40.0000000000"))