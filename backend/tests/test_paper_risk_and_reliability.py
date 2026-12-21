"""Tests for paper trading risk limits, kill switch, retries and catch-up."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import (
    PaperAccount,
    PaperOrder,
    PaperStrategyLink,
    PaperTradingControl,
)
from apps.paper_trading.services import (
    MAX_CANDLE_ATTEMPTS,
    PROCESSING_STALE_AFTER,
    catch_up_strategy_links,
    create_account,
    create_strategy_link,
    held_quantity,
    place_order,
    process_new_candles,
    set_auto_trading_paused,
    update_account_risk_limits,
    update_strategy_link,
)
from apps.paper_trading.tasks import catch_up_paper_strategy_links
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyConcurrencyError,
    StrategyRunResult,
    StrategySandboxError,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace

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


def make_instrument(**overrides):
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


class SequenceRunner:
    """Test runner that returns one scripted signal or error per call."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def run(self, request):
        self.calls.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return StrategyRunResult(signals=[result])


class PaperRiskTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        add_candle(self.instrument, 101, hour=1)
        add_candle(self.instrument, 102, hour=2)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={"window": 3},
            created_by=self.user,
        )

    def make_link(self, **overrides):
        options = {
            "account": self.account,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "quantity": Decimal("5"),
            "created_by": self.user,
        }
        options.update(overrides)
        return create_strategy_link(**options)


class RiskLimitServiceTests(PaperRiskTestCase):
    def test_create_and_update_risk_limits_with_validation(self):
        account = create_account(
            workspace=self.workspace,
            name="Limited",
            max_order_value=Decimal("500"),
            max_position_value=Decimal("1000"),
            daily_loss_limit=Decimal("100"),
        )
        self.assertEqual(account.max_order_value, Decimal("500"))
        self.assertEqual(account.max_position_value, Decimal("1000"))
        self.assertEqual(account.daily_loss_limit, Decimal("100"))

        with self.assertRaises(ValidationError) as ctx:
            create_account(
                workspace=self.workspace, name="Bad", max_order_value=Decimal("0")
            )
        self.assertIn("max_order_value", ctx.exception.message_dict)

        updated = update_account_risk_limits(
            account=account,
            limits={"max_order_value": None, "daily_loss_limit": Decimal("250")},
            actor=self.user,
        )
        self.assertIsNone(updated.max_order_value)
        self.assertEqual(updated.daily_loss_limit, Decimal("250"))
        self.assertEqual(updated.max_position_value, Decimal("1000"))
        self.assertTrue(
            AuditLog.objects.filter(action="paper_account.risk_limits_updated").exists()
        )

        with self.assertRaises(ValidationError) as ctx:
            update_account_risk_limits(
                account=updated, limits={"max_position_value": Decimal("-1")}
            )
        self.assertIn("max_position_value", ctx.exception.message_dict)

    def test_max_order_value_blocks_market_and_limit_orders(self):
        update_account_risk_limits(
            account=self.account, limits={"max_order_value": Decimal("500")}
        )

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("6"),
            )
        self.assertIn("order_value", ctx.exception.message_dict)
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=Decimal("6"),
                limit_price=Decimal("90"),
            )
        self.assertEqual(PaperOrder.objects.count(), 0)

        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("4"),
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)

    def test_max_position_value_blocks_buys_but_allows_sells(self):
        update_account_risk_limits(
            account=self.account, limits={"max_position_value": Decimal("500")}
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("4"),
        )

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("2"),
            )
        self.assertIn("position", ctx.exception.message_dict)

        sold = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("1"),
        )
        self.assertEqual(sold.status, PaperOrder.Status.FILLED)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("3"))

    def test_daily_loss_limit_blocks_buys_and_resets_next_utc_day(self):
        update_account_risk_limits(
            account=self.account, limits={"daily_loss_limit": Decimal("40")}
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
        )
        add_candle(self.instrument, 90, hour=3)

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        self.assertIn("daily_loss", ctx.exception.message_dict)

        sold = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("1"),
        )
        self.assertEqual(sold.status, PaperOrder.Status.FILLED)

        # Move the fills to yesterday: the loss no longer counts for today.
        yesterday = timezone.now() - timedelta(days=2)
        from apps.paper_trading.models import PaperFill

        PaperFill.objects.filter(order__account=self.account).update(filled_at=yesterday)
        allowed = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(allowed.status, PaperOrder.Status.FILLED)

    def test_risk_limit_api_update_and_permissions(self):
        member = User.objects.create_user(email="member@example.com")
        viewer = User.objects.create_user(email="viewer@example.com")
        outsider = User.objects.create_user(email="outsider@example.com")
        add_member(workspace=self.workspace, user=member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=viewer, role=Membership.Role.VIEWER)
        url = reverse(
            "paper_trading:account-detail",
            kwargs={"workspace_id": self.workspace.id, "account_id": self.account.id},
        )
        client = APIClient()

        client.force_authenticate(user=viewer)
        self.assertEqual(
            client.patch(
                url, {"max_order_value": "500", "daily_loss_limit": None}, format="json"
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        client.force_authenticate(user=outsider)
        self.assertEqual(
            client.patch(url, {"max_order_value": "500"}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        client.force_authenticate(user=member)
        response = client.patch(
            url,
            {"max_order_value": "500", "max_position_value": "1000", "daily_loss_limit": None},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["max_order_value"], "500.0000000000")
        self.assertEqual(response.data["max_position_value"], "1000.0000000000")
        self.assertIsNone(response.data["daily_loss_limit"])
        bad = client.patch(url, {"daily_loss_limit": "0"}, format="json")
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        empty = client.patch(url, {}, format="json")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)


class KillSwitchTests(PaperRiskTestCase):
    def test_kill_switch_pauses_all_links_and_resume_starts_at_latest_candle(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        set_auto_trading_paused(
            workspace=self.workspace, paused=True, actor=self.user
        )

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 0)
        self.assertEqual(PaperOrder.objects.count(), 0)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))

        # Catch-up also skips paused links.
        self.assertEqual(
            catch_up_strategy_links(runner=SequenceRunner([1])), 0
        )

        set_auto_trading_paused(
            workspace=self.workspace, paused=False, actor=self.user
        )
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)

        # The candle from the pause window is not traded after resume.
        self.assertEqual(
            process_new_candles(
                instrument=self.instrument,
                timeframe="1h",
                timestamps=[timestamp],
                runner=SequenceRunner([1]),
            ),
            0,
        )
        add_candle(self.instrument, 106, hour=4)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)
        actions = list(
            AuditLog.objects.filter(workspace=self.workspace).values_list(
                "action", flat=True
            )
        )
        self.assertIn("paper_trading.paused", actions)
        self.assertIn("paper_trading.resumed", actions)

    def test_kill_switch_does_not_stop_other_workspace_links(self):
        self.make_link()
        other_user = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_user)
        other_account = create_account(workspace=other_workspace, name="Other")
        other_strategy = create_strategy(workspace=other_workspace, name="Other")
        other_version = add_strategy_version(strategy=other_strategy, code="return [1]")
        create_strategy_link(
            account=other_account,
            strategy_version=other_version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
        )
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        set_auto_trading_paused(workspace=self.workspace, paused=True)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=SequenceRunner([1]),
        )

        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.filter(account=other_account).count(), 1)
        self.assertEqual(PaperOrder.objects.filter(account=self.account).count(), 0)

    def test_control_api_pause_resume_and_permissions(self):
        viewer = User.objects.create_user(email="viewer@example.com")
        add_member(workspace=self.workspace, user=viewer, role=Membership.Role.VIEWER)
        url = reverse(
            "paper_trading:control", kwargs={"workspace_id": self.workspace.id}
        )
        client = APIClient()
        client.force_authenticate(user=self.user)

        initial = client.get(url)
        self.assertEqual(initial.status_code, status.HTTP_200_OK)
        self.assertFalse(initial.data["auto_trading_paused"])

        paused = client.post(url, {"auto_trading_paused": True}, format="json")
        self.assertEqual(paused.status_code, status.HTTP_200_OK)
        self.assertTrue(paused.data["auto_trading_paused"])
        self.assertIsNotNone(paused.data["paused_at"])
        self.assertTrue(PaperTradingControl.objects.get(workspace=self.workspace).auto_trading_paused)

        client.force_authenticate(user=viewer)
        self.assertEqual(
            client.post(url, {"auto_trading_paused": False}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertTrue(client.get(url).data["auto_trading_paused"])

        client.force_authenticate(user=self.user)
        resumed = client.post(url, {"auto_trading_paused": False}, format="json")
        self.assertFalse(resumed.data["auto_trading_paused"])
        self.assertIsNone(resumed.data["paused_at"])


class PaperReliabilityTests(PaperRiskTestCase):
    def test_catch_up_processes_missed_candles_in_order(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        add_candle(self.instrument, 110, hour=4)

        processed = catch_up_strategy_links(runner=SequenceRunner([1, 0]))

        self.assertEqual(processed, 2)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=4))
        self.assertEqual(link.last_signal, 0)
        orders = list(PaperOrder.objects.order_by("created_at"))
        self.assertEqual([order.side for order in orders], ["buy", "sell"])
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("0"))

    def test_catch_up_task_uses_runner_and_beat_schedule(self):
        self.make_link()
        add_candle(self.instrument, 105, hour=3)
        runner = SequenceRunner([1])

        with patch("apps.paper_trading.services.get_runner", return_value=runner):
            processed = catch_up_paper_strategy_links()

        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)
        entry = settings.CELERY_BEAT_SCHEDULE["catch-up-paper-strategy-links"]
        self.assertEqual(
            entry["task"], "apps.paper_trading.tasks.catch_up_paper_strategy_links"
        )

    def test_failed_bar_retries_without_duplicate_orders(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        runner = SequenceRunner(
            [StrategySandboxError("secret internals"), 1, 1]
        )

        first = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=runner,
        )
        self.assertEqual(first, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(link.retry_count, 1)
        self.assertEqual(link.last_error, "The strategy sandbox failed.")
        self.assertEqual(PaperOrder.objects.count(), 0)

        second = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=runner,
        )
        self.assertEqual(second, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertEqual(link.retry_count, 0)
        self.assertEqual(link.last_error, "")
        self.assertEqual(PaperOrder.objects.count(), 1)

        third = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=runner,
        )
        self.assertEqual(third, 0)
        self.assertEqual(PaperOrder.objects.count(), 1)
        self.assertEqual(len(runner.calls), 2)

    def test_catch_up_retries_failed_bar_later(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        failing = SequenceRunner([StrategySandboxError("down"), StrategySandboxError("down")])
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=failing,
        )
        add_candle(self.instrument, 110, hour=4)

        processed = catch_up_strategy_links(runner=SequenceRunner([1, 0]))

        self.assertEqual(processed, 2)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=4))
        self.assertEqual(PaperOrder.objects.count(), 2)

    def test_bar_is_skipped_after_max_attempts(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        runner = SequenceRunner(
            [StrategySandboxError("down") for _ in range(MAX_CANDLE_ATTEMPTS)]
        )
        for _ in range(MAX_CANDLE_ATTEMPTS):
            process_new_candles(
                instrument=self.instrument,
                timeframe="1h",
                timestamps=[timestamp],
                runner=runner,
            )
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertEqual(link.retry_count, 0)
        self.assertTrue(link.auto_paused)
        self.assertIn("repeated sandbox failures", link.auto_pause_reason)

        # The link stays paused until the user resumes it.
        add_candle(self.instrument, 110, hour=4)
        processed = catch_up_strategy_links(runner=SequenceRunner([1]))
        self.assertEqual(processed, 0)
        self.assertEqual(PaperOrder.objects.count(), 0)

        link = update_strategy_link(link=link, is_active=True)
        self.assertFalse(link.auto_paused)
        add_candle(self.instrument, 111, hour=5)
        processed = catch_up_strategy_links(runner=SequenceRunner([1]))
        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_concurrency_error_retries_without_skipping_bar(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)

        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=FakeStrategyRunner(error=StrategyConcurrencyError("Too many sandbox runs")),
        )
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(link.retry_count, 0)
        self.assertIn("Too many sandbox runs", link.last_error)

        processed = catch_up_strategy_links(runner=SequenceRunner([1]))
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertEqual(link.last_error, "")
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_existing_order_for_candle_is_not_duplicated(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
            source_link=link,
            source_candle_at=timestamp,
        )
        link.processing_candle_at = timestamp
        link.processing_started_at = (
            timezone.now() - PROCESSING_STALE_AFTER - timedelta(seconds=1)
        )
        link.save(update_fields=["processing_candle_at", "processing_started_at"])
        runner = SequenceRunner([1])

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=runner,
        )

        self.assertEqual(processed, 1)
        self.assertEqual(runner.calls, [])
        self.assertEqual(PaperOrder.objects.count(), 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertIsNone(link.processing_candle_at)

    def test_active_processing_claim_blocks_and_stale_claim_is_recovered(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        link.processing_candle_at = timestamp
        link.processing_started_at = timezone.now()
        link.save(update_fields=["processing_candle_at", "processing_started_at"])

        self.assertEqual(
            catch_up_strategy_links(runner=SequenceRunner([1])),
            0,
        )
        self.assertEqual(PaperOrder.objects.count(), 0)

        link.processing_started_at = timezone.now() - PROCESSING_STALE_AFTER - timedelta(seconds=1)
        link.save(update_fields=["processing_started_at"])
        processed = catch_up_strategy_links(runner=SequenceRunner([1]))

        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_reactivating_link_starts_at_latest_candle(self):
        link = self.make_link()
        update_strategy_link(link=link, is_active=False)
        add_candle(self.instrument, 105, hour=3)

        link = update_strategy_link(link=link, is_active=True)

        self.assertEqual(link.last_candle_at, START + timedelta(hours=3))
        self.assertEqual(
            process_new_candles(
                instrument=self.instrument,
                timeframe="1h",
                timestamps=[START + timedelta(hours=3)],
                runner=SequenceRunner([1]),
            ),
            0,
        )
        self.assertEqual(PaperOrder.objects.count(), 0)
