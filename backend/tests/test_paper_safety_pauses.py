"""Tests for manual paper kill switches and automatic safety pauses."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder, PaperStrategyLink
from apps.paper_trading.services import (
    DRIFT_PAUSE_PREFIX,
    SANDBOX_FAILURE_PAUSE_REASON,
    create_account,
    create_strategy_link,
    evaluate_paper_safety_pauses,
    place_order,
    process_new_candles,
    set_account_trading_paused,
    set_auto_trading_paused,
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


def add_candle_at(instrument, price, timestamp, timeframe="1h"):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe=timeframe,
        timestamp=timestamp,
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


class SafetyPauseAutoResumeTests(SafetyPauseTestCase):
    def setUp(self):
        super().setUp()
        self.instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        self.day = timezone.now().astimezone(dt_timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

    def _limited_account(self, **kwargs):
        return create_account(
            workspace=self.workspace,
            name="Limited",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
            **kwargs,
        )

    def test_daily_loss_pause_auto_resumes_next_utc_day(self):
        account = self._limited_account(daily_loss_limit=Decimal("40"))
        link = self.make_link(account=account)
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        add_candle_at(self.instrument, 90, self.day + timedelta(hours=23))
        evening = self.day + timedelta(hours=23, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 1
        )
        account.refresh_from_db()
        link.refresh_from_db()
        self.assertTrue(account.auto_paused)
        self.assertFalse(link.auto_paused)
        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_account",
            source_id=str(account.id),
        )
        # Pretend the link still trails an old bar when the pause clears.
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            last_candle_at=self.day + timedelta(hours=21),
            processing_candle_at=self.day + timedelta(hours=21),
            retry_count=2,
            last_error="old error",
        )
        add_candle_at(self.instrument, "90.5", self.day + timedelta(hours=24))
        next_day = self.day + timedelta(hours=24, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=next_day), 0
        )
        account.refresh_from_db()
        link.refresh_from_db()
        self.assertFalse(account.auto_paused)
        self.assertEqual(account.auto_pause_reason, "")
        self.assertIsNone(account.auto_paused_at)
        self.assertEqual(
            link.last_candle_at, self.day + timedelta(hours=24)
        )
        self.assertIsNone(link.processing_candle_at)
        self.assertEqual(link.retry_count, 0)
        self.assertEqual(link.last_error, "")
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_resumed"
            ).count(),
            1,
        )
        # Idempotent: a further evaluation does not resume or audit again.
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=next_day), 0
        )
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_resumed"
            ).count(),
            1,
        )

    def test_workspace_daily_loss_pause_resumes_when_limit_raised(self):
        link = self.make_link()
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        add_candle_at(self.instrument, 90, self.day + timedelta(hours=23))
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_daily_loss": Decimal("40")},
        )
        evening = self.day + timedelta(hours=23, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 1
        )
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        self.assertIn("workspace daily loss", self.account.auto_pause_reason.lower())
        # The loss still breaches the limit, so it stays paused.
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_daily_loss": Decimal("100")},
        )
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)
        self.assertFalse(link.auto_paused)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_resumed"
            ).exists()
        )

    @override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)
    def test_data_quality_pause_auto_resumes_when_candles_recover(self):
        link = self.make_link()
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        good_time = self.day + timedelta(hours=22, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=good_time), 0
        )
        # Drop two hourly candles: quality turns bad and pauses the link.
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=25))
        bad_time = self.day + timedelta(hours=25, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=bad_time), 1
        )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertIn("data quality", link.auto_pause_reason.lower())
        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_strategy_link",
            source_id=str(link.id),
        )
        # Fill the gap: the next evaluation resumes the link from the newest bar.
        add_candle_at(self.instrument, 101, self.day + timedelta(hours=23))
        add_candle_at(self.instrument, "101.5", self.day + timedelta(hours=24))
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=bad_time), 0
        )
        link.refresh_from_db()
        self.assertFalse(link.auto_paused)
        self.assertEqual(link.auto_pause_reason, "")
        self.assertIsNone(link.auto_paused_at)
        self.assertEqual(link.last_candle_at, self.day + timedelta(hours=25))
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).count(),
            1,
        )
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=bad_time), 0
        )
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).count(),
            1,
        )

    def test_repeated_failure_pause_resumes_after_cooldown(self):
        link = self.make_link()
        hour = timezone.now().astimezone(dt_timezone.utc).replace(
            minute=0, second=0, microsecond=0
        )
        add_candle_at(self.instrument, 100, hour - timedelta(hours=1))
        add_candle_at(self.instrument, 101, hour)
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
                timestamps=[hour],
                runner=runner,
            )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertEqual(link.auto_pause_reason, SANDBOX_FAILURE_PAUSE_REASON)
        # Too early: the cooldown has not elapsed.
        self.assertEqual(
            evaluate_paper_safety_pauses(
                workspace=self.workspace, now=timezone.now()
            ),
            0,
        )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            auto_paused_at=timezone.now() - timedelta(minutes=61)
        )
        self.assertEqual(
            evaluate_paper_safety_pauses(
                workspace=self.workspace, now=timezone.now()
            ),
            0,
        )
        link.refresh_from_db()
        self.assertFalse(link.auto_paused)
        self.assertEqual(link.last_candle_at, hour)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).exists()
        )
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.SAFETY_PAUSE,
                source_type="paper_strategy_link",
                source_id=str(link.id),
                is_resolved=False,
            ).exists()
        )

    @override_settings(PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES=0)
    def test_zero_cooldown_keeps_failure_pause_for_manual_resume(self):
        link = self.make_link()
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        evening = self.day + timedelta(hours=22, minutes=30)
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            auto_paused=True,
            auto_pause_reason=SANDBOX_FAILURE_PAUSE_REASON,
            auto_paused_at=evening - timedelta(days=10),
        )
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).exists()
        )

    def test_drift_pause_stays_manual(self):
        link = self.make_link()
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        evening = self.day + timedelta(hours=23, minutes=30)
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            auto_paused=True,
            auto_pause_reason=DRIFT_PAUSE_PREFIX + "return gap too wide",
            auto_paused_at=evening - timedelta(days=3),
        )
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertTrue(link.auto_pause_reason.startswith(DRIFT_PAUSE_PREFIX))
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).exists()
        )

    def test_manual_account_kill_switch_blocks_auto_resume(self):
        account = self._limited_account(daily_loss_limit=Decimal("40"))
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        add_candle_at(self.instrument, 90, self.day + timedelta(hours=23))
        evening = self.day + timedelta(hours=23, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 1
        )
        set_account_trading_paused(account=account, paused=True)
        next_day = self.day + timedelta(hours=24, minutes=30)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=next_day), 0
        )
        account.refresh_from_db()
        self.assertTrue(account.trading_paused)
        self.assertTrue(account.auto_paused)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_resumed"
            ).exists()
        )

    def test_workspace_kill_switch_holds_link_auto_resume(self):
        link = self.make_link()
        add_candle_at(self.instrument, 100, self.day + timedelta(hours=21))
        add_candle_at(self.instrument, "100.5", self.day + timedelta(hours=22))
        evening = self.day + timedelta(hours=22, minutes=30)
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            auto_paused=True,
            auto_pause_reason=SANDBOX_FAILURE_PAUSE_REASON,
            auto_paused_at=evening - timedelta(days=1),
            last_candle_at=self.day + timedelta(hours=21),
        )
        set_auto_trading_paused(workspace=self.workspace, paused=True)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        set_auto_trading_paused(workspace=self.workspace, paused=False)
        self.assertEqual(
            evaluate_paper_safety_pauses(workspace=self.workspace, now=evening), 0
        )
        link.refresh_from_db()
        self.assertFalse(link.auto_paused)
        self.assertEqual(link.last_candle_at, self.day + timedelta(hours=22))
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_strategy_link.auto_resumed"
            ).exists()
        )
