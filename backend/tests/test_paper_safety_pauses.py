"""Tests for manual paper kill switches and automatic safety pauses."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    evaluate_paper_safety_pauses,
    place_order,
    process_new_candles,
    set_account_trading_paused,
    update_strategy_link,
)
from apps.strategies.runner import StrategyRunResult, StrategySandboxError
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, AuditLog, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    update_portfolio_limits,
)

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


def add_candle(instrument, price, hour=0, timeframe="1h"):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe=timeframe,
        timestamp=START + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class SequenceRunner:
    def __init__(self, results):
        self.results = list(results)

    def run(self, request):
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return StrategyRunResult(signals=[result])


class SafetyPauseTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        add_candle(self.instrument, 100, hour=0)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
        )
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="x = 1\n")

    def make_link(self, **overrides):
        data = {
            "account": self.account,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "quantity": Decimal("5"),
            "created_by": self.user,
        }
        data.update(overrides)
        return create_strategy_link(**data)


class AccountKillSwitchTests(SafetyPauseTestCase):
    def test_manual_account_pause_blocks_new_risk_but_allows_close(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        set_account_trading_paused(
            account=self.account, paused=True, actor=self.user
        )
        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        self.assertIn("account", ctx.exception.message_dict)

        closed = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("2"),
        )
        self.assertEqual(closed.status, PaperOrder.Status.FILLED)

        resumed = set_account_trading_paused(
            account=self.account, paused=False, actor=self.user
        )
        self.assertFalse(resumed.trading_paused)
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        actions = list(
            AuditLog.objects.filter(workspace=self.workspace).values_list(
                "action", flat=True
            )
        )
        self.assertIn("paper_account.paused", actions)
        self.assertIn("paper_account.resumed", actions)

    def test_account_control_api_permissions_and_pause_resume(self):
        member = User.objects.create_user(email="member@example.com")
        viewer = User.objects.create_user(email="viewer@example.com")
        outsider = User.objects.create_user(email="outsider@example.com")
        add_member(workspace=self.workspace, user=member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=viewer, role=Membership.Role.VIEWER)
        url = reverse(
            "paper_trading:account-control",
            kwargs={"workspace_id": self.workspace.id, "account_id": self.account.id},
        )
        client = APIClient()
        client.force_authenticate(user=viewer)
        self.assertEqual(client.get(url).status_code, status.HTTP_200_OK)
        self.assertEqual(
            client.post(url, {"trading_paused": True}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        client.force_authenticate(user=outsider)
        self.assertEqual(client.get(url).status_code, status.HTTP_404_NOT_FOUND)

        client.force_authenticate(user=member)
        paused = client.post(url, {"trading_paused": True}, format="json")
        self.assertEqual(paused.status_code, status.HTTP_200_OK)
        self.assertTrue(paused.data["trading_paused"])
        self.assertTrue(client.get(url).data["trading_paused"])
        resumed = client.post(url, {"trading_paused": False}, format="json")
        self.assertFalse(resumed.data["trading_paused"])
        self.assertFalse(resumed.data["auto_paused"])


class AutomaticSafetyPauseTests(SafetyPauseTestCase):
    def test_account_daily_loss_breach_auto_pauses_account(self):
        account = create_account(
            workspace=self.workspace,
            name="Limited",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
            daily_loss_limit=Decimal("40"),
        )
        add_candle(self.instrument, 100, hour=1)
        place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        add_candle(self.instrument, 90, hour=2)
        paused = evaluate_paper_safety_pauses(workspace=self.workspace)
        self.assertEqual(paused, 1)
        account.refresh_from_db()
        self.assertTrue(account.auto_paused)
        self.assertIn("daily loss", account.auto_pause_reason.lower())
        self.assertIsNotNone(account.auto_paused_at)
        self.assertTrue(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.SAFETY_PAUSE,
                source_type="paper_account",
                source_id=str(account.id),
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_paused"
            ).exists()
        )
        with self.assertRaises(ValidationError):
            place_order(
                account=account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        # Closing risk still passes while the account is paused.
        sold = place_order(
            account=account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("2"),
        )
        self.assertEqual(sold.status, PaperOrder.Status.FILLED)

        # Evaluation is idempotent and does not spam alerts.
        self.assertEqual(evaluate_paper_safety_pauses(workspace=self.workspace), 0)
        self.assertEqual(
            Alert.objects.filter(
                workspace=self.workspace, kind=Alert.Kind.SAFETY_PAUSE
            ).count(),
            1,
        )

    def test_workspace_daily_loss_limit_pauses_accounts(self):
        add_candle(self.instrument, 100, hour=1)
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_daily_loss": Decimal("40")},
        )
        add_candle(self.instrument, 80, hour=2)
        self.assertEqual(evaluate_paper_safety_pauses(workspace=self.workspace), 1)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        self.assertIn("workspace daily loss", self.account.auto_pause_reason.lower())

    @override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)
    def test_stale_data_auto_pauses_link(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=1)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=1)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 0)
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertIn("data quality", link.auto_pause_reason.lower())
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertTrue(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.SAFETY_PAUSE,
                source_type="paper_strategy_link",
                source_id=str(link.id),
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_paused"
            ).exists()
        )
        resumed = update_strategy_link(link=link, is_active=True)
        self.assertFalse(resumed.auto_paused)

    def test_repeated_runner_failures_auto_pause_link(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=1)
        timestamp = START + timedelta(hours=1)
        runner = SequenceRunner(
            [
                StrategySandboxError("down"),
                StrategySandboxError("down"),
                StrategySandboxError("down"),
            ]
        )
        for _ in range(3):
            process_new_candles(
                instrument=self.instrument,
                timeframe="1h",
                timestamps=[timestamp],
                runner=runner,
            )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertIn("repeated sandbox failures", link.auto_pause_reason.lower())
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertEqual(
            Alert.objects.filter(
                workspace=self.workspace, kind=Alert.Kind.SAFETY_PAUSE
            ).count(),
            1,
        )
        link = update_strategy_link(link=link, is_active=True)
        self.assertFalse(link.auto_paused)
        add_candle(self.instrument, 110, hour=2)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=2)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_safety_pause_task_is_scheduled(self):
        from django.conf import settings

        entry = settings.CELERY_BEAT_SCHEDULE["evaluate-paper-safety-pauses"]
        self.assertEqual(
            entry["task"], "apps.paper_trading.tasks.evaluate_paper_safety_pauses"
        )
        entry = settings.CELERY_BEAT_SCHEDULE["process-alert-deliveries"]
        self.assertEqual(
            entry["task"], "apps.workspaces.tasks.process_alert_deliveries"
        )
