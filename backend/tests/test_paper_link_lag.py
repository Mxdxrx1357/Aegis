"""Focused tests for worker lag alerting on paper strategy links."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from django.test import TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperStrategyLink
from apps.paper_trading.services import create_account, create_strategy_link, evaluate_paper_link_lag
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert
from apps.workspaces.services import create_workspace


class PaperLinkLagTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="lag@example.com")
        self.workspace = create_workspace(name="Lag Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        base = datetime(2025, 1, 1, tzinfo=timezone.utc)
        for hour in range(6):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=base + timedelta(hours=hour),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("1"),
            )

    def test_behind_raises_alert(self):
        # Link has only processed the first bar; 5 bars remain.
        self.link.last_candle_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
        self.link.save(update_fields=["last_candle_at"])
        triggered = evaluate_paper_link_lag(workspace=self.workspace)
        self.assertEqual(triggered, 1)
        self.assertTrue(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.WORKER_LAG,
                source_type="paper_strategy_link",
                source_id=str(self.link.id),
                is_resolved=False,
            ).exists()
        )

    def test_caught_up_does_not_alert(self):
        # Link is fully caught up.
        self.link.last_candle_at = datetime(2025, 1, 1, 5, tzinfo=timezone.utc)
        self.link.save(update_fields=["last_candle_at"])
        triggered = evaluate_paper_link_lag(workspace=self.workspace)
        self.assertEqual(triggered, 0)
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.WORKER_LAG,
                is_resolved=False,
            ).exists()
        )

    def test_caught_up_resolves_open_alert(self):
        # Open an alert first, then catch up.
        self.link.last_candle_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
        self.link.save(update_fields=["last_candle_at"])
        evaluate_paper_link_lag(workspace=self.workspace)
        self.assertTrue(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.WORKER_LAG,
                is_resolved=False,
            ).exists()
        )
        self.link.last_candle_at = datetime(2025, 1, 1, 5, tzinfo=timezone.utc)
        self.link.save(update_fields=["last_candle_at"])
        evaluate_paper_link_lag(workspace=self.workspace)
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.WORKER_LAG,
                is_resolved=False,
            ).exists()
        )

class PaperLinkLagAutoPauseTests(TestCase):
    def setUp(self):
        from apps.accounts.models import User
        from apps.markets.models import Candle, Instrument
        from apps.paper_trading.models import PaperStrategyLink
        from apps.paper_trading.services import create_account, create_strategy_link, evaluate_paper_link_lag
        from apps.strategies.services import add_strategy_version, create_strategy
        from apps.workspaces.services import create_workspace
        from decimal import Decimal
        from datetime import datetime, timedelta, timezone as dt_timezone

        self.user = User.objects.create_user(email="lag2@example.com")
        self.workspace = create_workspace(name="Lag Desk 2", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ethereum / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Momentum2")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        base = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        for hour in range(12):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=base + timedelta(hours=hour),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("1"),
            )
        self.link.last_candle_at = base
        self.link.save(update_fields=["last_candle_at"])

    def test_severe_lag_auto_pauses_link_after_consecutive_lags(self):
        from apps.paper_trading.services import evaluate_paper_link_lag

        evaluate_paper_link_lag(workspace=self.workspace)
        self.link.refresh_from_db()
        self.assertFalse(self.link.auto_paused)
        self.assertEqual(self.link.lag_count, 1)
        evaluate_paper_link_lag(workspace=self.workspace)
        self.link.refresh_from_db()
        self.assertEqual(self.link.lag_count, 2)
        evaluate_paper_link_lag(workspace=self.workspace)
        self.link.refresh_from_db()
        self.assertTrue(self.link.auto_paused)

    def test_recovery_resets_lag_count(self):
        from apps.paper_trading.services import evaluate_paper_link_lag

        evaluate_paper_link_lag(workspace=self.workspace)
        self.link.refresh_from_db()
        self.assertEqual(self.link.lag_count, 1)
        # Catch up to the latest candle.
        from apps.markets.models import Candle

        latest = (
            Candle.objects.filter(instrument=self.instrument, timeframe="1h")
            .order_by("-timestamp")
            .first()
            .timestamp
        )
        self.link.last_candle_at = latest
        self.link.save(update_fields=["last_candle_at"])
        evaluate_paper_link_lag(workspace=self.workspace)
        self.link.refresh_from_db()
        self.assertEqual(self.link.lag_count, 0)
