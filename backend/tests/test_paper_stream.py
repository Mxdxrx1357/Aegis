from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperOrder
from apps.paper_trading.services import account_intraday_pnl
from apps.workspaces.services import create_workspace


class PaperAccountStreamTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("1000"),
            cash=Decimal("900"),
            created_by=self.user,
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def _candle(self, when, close):
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=when,
            open=Decimal(close),
            high=Decimal(close),
            low=Decimal(close),
            close=Decimal(close),
            volume=Decimal("1"),
        )

    def test_intraday_pnl_includes_open_position_price_change(self):
        now = datetime.now(dt_timezone.utc).replace(
            hour=12, minute=0, second=0, microsecond=0
        )
        yesterday = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        self._candle(yesterday, "100")
        PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("1"),
            status=PaperOrder.Status.FILLED,
            filled_at=yesterday,
        )
        from apps.paper_trading.models import PaperFill

        order = self.account.orders.first()
        PaperFill.objects.create(
            order=order,
            quantity=Decimal("1"),
            price=Decimal("100"),
            fee=Decimal("0"),
            filled_at=yesterday,
        )
        self._candle(now, "130")
        payload = account_intraday_pnl(self.account, now=now)
        self.assertEqual(payload["equity"], Decimal("1030.0000000000"))
        self.assertEqual(payload["day_start_equity"], Decimal("1000.0000000000"))
        self.assertEqual(payload["daily_pnl"], Decimal("30.0000000000"))

    def test_stream_returns_snapshot_event(self):
        url = f"/api/v1/workspaces/{self.workspace.id}/paper/accounts/{self.account.id}/stream/"
        response = self.client.get(url + "?max_events=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/event-stream")
        body = b"".join(response.streaming_content).decode()
        response.close()
        self.assertIn("event: snapshot", body)
        self.assertIn('"intraday"', body)
        self.assertIn('"daily_pnl"', body)

    def test_stream_accepts_event_stream_accept_header(self):
        # Browsers open the stream with EventSource, which sends
        # "Accept: text/event-stream". That must not be rejected with 406.
        url = f"/api/v1/workspaces/{self.workspace.id}/paper/accounts/{self.account.id}/stream/"
        response = self.client.get(
            url + "?max_events=1", HTTP_ACCEPT="text/event-stream"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/event-stream")
        # Identity encoding keeps the frontend proxy from gzip-buffering events.
        self.assertEqual(response["Content-Encoding"], "identity")
        body = b"".join(response.streaming_content).decode()
        response.close()
        self.assertIn("event: snapshot", body)

    def test_stream_snapshot_reflects_changes_made_while_open(self):
        url = f"/api/v1/workspaces/{self.workspace.id}/paper/accounts/{self.account.id}/stream/"
        response = self.client.get(url + "?max_events=2")
        events = iter(response.streaming_content)
        first = next(events).decode()
        self.assertIn('"trading_paused": false', first)
        # Another request pauses the account while the stream is open. The
        # stream must build the next snapshot from the database, not resend
        # the account object it loaded when the connection opened.
        PaperAccount.objects.filter(pk=self.account.pk).update(trading_paused=True)
        second = next(events).decode()
        response.close()
        self.assertIn('"trading_paused": true', second)

    def test_stream_rejects_other_workspace(self):
        other = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other)
        url = f"/api/v1/workspaces/{other_workspace.id}/paper/accounts/{self.account.id}/stream/"
        self.assertEqual(self.client.get(url).status_code, 404)
