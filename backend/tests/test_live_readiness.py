from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.brokers.models import (
    BrokerConnection,
    BrokerReconciliationReport,
    BrokerStrategyLink,
)
from apps.brokers.services import (
    create_broker_connection,
    live_link_readiness,
    live_promotion_checklist,
    verify_broker_connection,
)
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import (
    PaperAccount,
    PaperFill,
    PaperOrder,
    PaperStrategyLink,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import WorkspacePortfolioLimits
from apps.workspaces.services import create_workspace


@override_settings(ALLOW_LIVE_TRADING=True, BROKER_REQUIRE_LIVE_APPROVAL=False)
class LiveReadinessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        WorkspacePortfolioLimits.objects.create(
            workspace=self.workspace, max_daily_loss=Decimal("100")
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=datetime(2025, 3, 10, 12, tzinfo=dt_timezone.utc),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.user,
        )
        self.connection = create_broker_connection(
            workspace=self.workspace,
            name="Live",
            provider=BrokerConnection.PROVIDER_SIMULATED,
            mode=BrokerConnection.MODE_LIVE,
            credentials={"starting_cash": "1000"},
            actor=self.user,
        )
        verify_broker_connection(self.connection, actor=self.user)
        BrokerReconciliationReport.objects.create(
            connection=self.connection,
            status=BrokerReconciliationReport.STATUS_OK,
        )
        self.connection.refresh_from_db()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def _complete_backtest(self):
        return BacktestRun.objects.create(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 2, tzinfo=dt_timezone.utc),
            status=BacktestRun.Status.COMPLETED,
        )

    def _paper_trade(self):
        account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Paper",
            initial_cash=Decimal("1000"),
            cash=Decimal("900"),
            created_by=self.user,
        )
        link = PaperStrategyLink.objects.create(
            account=account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        order = PaperOrder.objects.create(
            account=account,
            instrument=self.instrument,
            source_link=link,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("1"),
            status=PaperOrder.Status.FILLED,
            filled_at=datetime(2025, 3, 10, 13, tzinfo=dt_timezone.utc),
        )
        PaperFill.objects.create(
            order=order,
            quantity=Decimal("1"),
            price=Decimal("100"),
            filled_at=datetime(2025, 3, 10, 13, tzinfo=dt_timezone.utc),
        )
        return link

    def test_checklist_uses_workspace_limits(self):
        checklist = live_promotion_checklist(self.connection)
        by_key = {item["key"]: item for item in checklist["checks"]}
        self.assertTrue(by_key["daily_loss_limit_set"]["ok"])
        self.assertTrue(by_key["reconciliation_clean"]["ok"])

    def test_checklist_reports_missing_limits_without_crashing(self):
        self.workspace.portfolio_limits.delete()
        checklist = live_promotion_checklist(self.connection)
        by_key = {item["key"]: item for item in checklist["checks"]}
        self.assertFalse(by_key["daily_loss_limit_set"]["ok"])

    def test_live_link_blocked_until_all_checks_pass(self):
        payload = {
            "strategy_version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "quantity": "1",
        }
        url = f"/api/v1/workspaces/{self.workspace.id}/brokers/{self.connection.id}/strategies/"
        blocked = self.client.post(url, payload, format="json")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("backtest_completed", str(blocked.json()))
        self.assertIn("strategy_live_approved", str(blocked.json()))
        self.assertIn("paper_track_record", str(blocked.json()))
        self.assertFalse(BrokerStrategyLink.objects.exists())

        # Approve the version with a second owner, add a backtest and a paper trade.
        approver = User.objects.create_user(email="approver@example.com")
        from apps.workspaces.services import add_member
        from apps.workspaces.models import Membership

        add_member(
            workspace=self.workspace, user=approver, role=Membership.Role.ADMIN
        )
        second = APIClient()
        second.force_authenticate(user=approver)
        base = f"/api/v1/workspaces/{self.workspace.id}/strategies/{self.strategy.id}/versions/{self.version.id}"
        # Enable version approval for this check and fully approve it.
        from apps.strategies.services import (
            approve_version_live_approval,
            request_version_live_approval,
        )

        with override_settings(STRATEGY_REQUIRE_LIVE_APPROVAL=True):
            request_version_live_approval(self.version, actor=self.user)
            approve_version_live_approval(
                self.version, actor=approver, confirm_review=True
            )
            self._complete_backtest()
            self._paper_trade()
            readiness = live_link_readiness(self.connection, self.version)
            self.assertTrue(readiness["ready"], readiness["checks"])
            created = self.client.post(url, payload, format="json")
        self.assertEqual(created.status_code, 201)
        link_id = created.json()["id"]
        readiness_url = (
            f"/api/v1/workspaces/{self.workspace.id}/brokers/strategy-links/{link_id}/readiness/"
        )
        response = self.client.get(readiness_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("checks", response.json())

    def test_reactivating_live_link_runs_readiness_gate(self):
        with override_settings(STRATEGY_REQUIRE_LIVE_APPROVAL=False):
            from apps.brokers.services import create_broker_strategy_link

            # Create with full checks is covered above; simulate a stale link that
            # becomes inactive and then fails the gate when reactivated.
            self._complete_backtest()
            self._paper_trade()
            link = create_broker_strategy_link(
                connection=self.connection,
                strategy_version=self.version,
                instrument=self.instrument,
                timeframe="1h",
                quantity=Decimal("1"),
                actor=self.user,
            )
            link.is_active = False
            link.save(update_fields=["is_active"])
            # Remove the reconciliation report so the connection checklist fails.
            BrokerReconciliationReport.objects.all().delete()
            with self.assertRaises(ValidationError) as ctx:
                from apps.brokers.services import update_broker_strategy_link

                update_broker_strategy_link(
                    link, {"is_active": True}, actor=self.user
                )
            self.assertIn("reconciliation_clean", str(ctx.exception))
