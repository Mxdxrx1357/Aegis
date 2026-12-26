from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import ShareLink
from apps.workspaces.services import create_workspace


class ShareLinkTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse("workspace-share-links", kwargs={"workspace_id": self.workspace.id})

    def test_public_report_link_works_without_login(self):
        created = self.client.post(self.url, {"section": "digest", "expires_in_days": 1}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        path = created.json()["path"]
        anon = APIClient()
        response = anon.get(path)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(b"open_alerts", response.content)

    def test_expired_and_revoked_links_fail(self):
        created = self.client.post(self.url, {"section": "digest"}, format="json")
        path = created.json()["path"]
        link_id = created.json()["id"]
        ShareLink.objects.filter(pk=link_id).update(expires_at=timezone.now() - timezone.timedelta(minutes=1))
        self.assertEqual(APIClient().get(path).status_code, status.HTTP_410_GONE)
        ShareLink.objects.filter(pk=link_id).update(expires_at=timezone.now() + timezone.timedelta(days=1))
        delete_url = reverse("workspace-share-link-revoke", kwargs={"workspace_id": self.workspace.id, "link_id": link_id})
        self.assertEqual(self.client.delete(delete_url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(APIClient().get(path).status_code, status.HTTP_404_NOT_FOUND)

    def test_backtest_share_link_returns_run_summary(self):
        from apps.backtesting.models import BacktestRun
        from apps.markets.models import Instrument
        from apps.strategies.services import add_strategy_version, create_strategy
        from datetime import datetime, timezone as dt_timezone

        instrument = Instrument.objects.create(
            symbol="BTCUSDT", name="Bitcoin", market=Instrument.Market.CRYPTO,
            exchange="BINANCE", base_currency="BTC", quote_currency="USDT",
        )
        strategy = create_strategy(workspace=self.workspace, name="Momentum", created_by=self.user)
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return []\n",
            parameters={},
            created_by=self.user,
        )
        run = BacktestRun.objects.create(
            workspace=self.workspace, strategy_version=version, instrument=instrument,
            timeframe="1h", start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 2, tzinfo=dt_timezone.utc),
        )
        created = self.client.post(self.url, {"backtest_run_id": str(run.id)}, format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        response = APIClient().get(created.json()["path"])
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["run"]["id"], str(run.id))
