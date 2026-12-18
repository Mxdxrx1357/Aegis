"""Tests for automatic paper trading through strategy links."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperOrder, PaperStrategyLink
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    held_quantity,
    process_new_candles,
)
from apps.paper_trading.tasks import run_paper_strategy_links
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import FakeStrategyRunner, StrategyRunResult, StrategySandboxError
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
    """Test runner that returns one scripted signal per call."""

    def __init__(self, signals):
        self.signals = list(signals)
        self.calls = []

    def run(self, request):
        self.calls.append(request)
        return StrategyRunResult(signals=[self.signals.pop(0)])


class PaperStrategyLinkTestCase(TestCase):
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


class PaperStrategyLinkServiceTests(PaperStrategyLinkTestCase):
    def test_create_link_starts_after_latest_stored_candle(self):
        link = self.make_link(parameters={"window": 4})

        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(link.parameters, {"window": 4})
        self.assertEqual(link.quantity, Decimal("5.000000000000"))
        self.assertTrue(link.is_active)
        entry = AuditLog.objects.get(action="paper_strategy_link.created")
        self.assertEqual(entry.target_id, str(link.id))
        self.assertEqual(entry.actor, self.user)

    def test_create_link_rejects_other_workspace_version(self):
        other_user = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_user)
        other_strategy = create_strategy(workspace=other_workspace, name="Foreign")
        foreign_version = add_strategy_version(strategy=other_strategy, code="x = 1\n")

        with self.assertRaises(ValidationError) as ctx:
            self.make_link(strategy_version=foreign_version)

        self.assertIn("strategy_version", ctx.exception.message_dict)
        self.assertEqual(PaperStrategyLink.objects.count(), 0)

    def test_create_link_rejects_duplicate_bad_quantity_and_timeframe(self):
        self.make_link()
        with self.assertRaises(ValidationError) as ctx:
            self.make_link()
        self.assertIn("strategy_version", ctx.exception.message_dict)

        with self.assertRaises(ValidationError) as ctx:
            self.make_link(quantity=Decimal("0"))
        self.assertIn("quantity", ctx.exception.message_dict)

        with self.assertRaises(ValidationError) as ctx:
            self.make_link(timeframe="2h")
        self.assertIn("timeframe", ctx.exception.message_dict)

    def test_database_rejects_non_positive_quantity(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperStrategyLink.objects.create(
                account=self.account,
                strategy_version=self.version,
                instrument=self.instrument,
                timeframe="1h",
                quantity=Decimal("0"),
            )

    def test_new_candle_with_long_signal_buys_and_flat_signal_sells(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        new_candle = START + timedelta(hours=3)
        runner = SequenceRunner([1])

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[new_candle],
            runner=runner,
        )

        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, new_candle)
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        self.assertEqual(runner.calls[0].prices, [100.0, 101.0, 102.0, 105.0])
        self.assertEqual(runner.calls[0].parameters, {"window": 3})
        order = PaperOrder.objects.get()
        self.assertEqual(order.side, PaperOrder.Side.BUY)
        self.assertEqual(order.quantity, Decimal("5"))
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.get().price, Decimal("105"))
        self.assertIsNone(order.created_by)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("5"))

        add_candle(self.instrument, 110, hour=4)
        next_candle = START + timedelta(hours=4)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[next_candle],
            runner=SequenceRunner([0]),
        )

        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_signal, 0)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("0"))
        sell = PaperOrder.objects.filter(side=PaperOrder.Side.SELL).get()
        self.assertEqual(sell.fills.get().price, Decimal("110"))

    def test_short_signal_flips_long_position_to_short(self):
        self.make_link()
        add_candle(self.instrument, 105, hour=3)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=SequenceRunner([1]),
        )
        add_candle(self.instrument, 110, hour=4)

        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=SequenceRunner([-1]),
        )

        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-5"))
        self.assertEqual(PaperOrder.objects.filter(status="filled").count(), 2)
        flip = PaperOrder.objects.order_by("created_at").last()
        self.assertEqual(flip.side, PaperOrder.Side.SELL)
        self.assertEqual(flip.quantity, Decimal("10"))

    def test_same_candle_is_processed_once(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        runner = SequenceRunner([1])

        first = process_new_candles(
            instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
        )
        second = process_new_candles(
            instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
        )
        old = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=2)],
            runner=runner,
        )

        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(old, 0)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(PaperOrder.objects.count(), 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)

    def test_inactive_link_or_account_and_other_filters_are_skipped(self):
        inactive_link = self.make_link()
        inactive_link.is_active = False
        inactive_link.save(update_fields=["is_active"])
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        runner = SequenceRunner([1])

        self.assertEqual(
            process_new_candles(
                instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
            ),
            0,
        )

        active_link = self.make_link(
            strategy_version=add_strategy_version(strategy=self.strategy, code="x = 1\n")
        )
        self.account.is_active = False
        self.account.save(update_fields=["is_active"])
        self.assertEqual(
            process_new_candles(
                instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
            ),
            0,
        )
        self.assertIsNone(active_link.last_signal)
        self.assertEqual(PaperOrder.objects.count(), 0)

        self.account.is_active = True
        self.account.save(update_fields=["is_active"])
        self.assertEqual(
            process_new_candles(
                instrument=self.instrument, timeframe="4h", timestamps=[timestamp], runner=runner
            ),
            0,
        )

    def test_sandbox_failure_retries_then_skips_after_max_attempts(self):
        link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        runner = FakeStrategyRunner(error=StrategySandboxError("secret internals"))

        for attempt in (1, 2):
            processed = process_new_candles(
                instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
            )
            self.assertEqual(processed, 1)
            link.refresh_from_db()
            self.assertEqual(link.last_error, "The strategy sandbox failed.")
            self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
            self.assertEqual(link.retry_count, attempt)
            self.assertEqual(PaperOrder.objects.count(), 0)

        processed = process_new_candles(
            instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
        )
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertEqual(link.retry_count, 0)
        retry = process_new_candles(
            instrument=self.instrument, timeframe="1h", timestamps=[timestamp], runner=runner
        )
        self.assertEqual(retry, 0)

    def test_insufficient_cash_records_error_and_stores_no_order(self):
        poor = create_account(
            workspace=self.workspace, name="Small", initial_cash=Decimal("100")
        )
        link = self.make_link(account=poor, quantity=Decimal("100"))
        add_candle(self.instrument, 105, hour=3)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=SequenceRunner([1]),
        )

        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_signal, 1)
        self.assertIn("Insufficient cash", link.last_error)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_task_parses_timestamps_and_uses_configured_runner(self):
        self.make_link()
        add_candle(self.instrument, 105, hour=3)
        runner = SequenceRunner([1])

        with patch("apps.paper_trading.services.get_runner", return_value=runner):
            processed = run_paper_strategy_links(
                str(self.instrument.id),
                "1h",
                [(START + timedelta(hours=3)).isoformat()],
            )

        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_ingesting_a_new_candle_queues_the_task(self):
        from apps.markets.ingestion import candles_ingested  # noqa: F401 - import check

        record = CandleRecord(
            timestamp=START + timedelta(hours=3),
            open=Decimal("105"),
            high=Decimal("105"),
            low=Decimal("105"),
            close=Decimal("105"),
            volume=Decimal("1"),
        )
        with patch("apps.paper_trading.tasks.run_paper_strategy_links.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                ingest_candles(
                    instrument=self.instrument, timeframe="1h", records=[record]
                )

        delay.assert_called_once()
        args = delay.call_args.args
        self.assertEqual(args[0], str(self.instrument.id))
        self.assertEqual(args[1], "1h")
        self.assertEqual(
            args[2], [(START + timedelta(hours=3)).isoformat()]
        )


class PaperStrategyLinkApiTests(PaperStrategyLinkTestCase):
    def setUp(self):
        super().setUp()
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        add_member(
            workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER
        )
        add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.client = APIClient()

    def list_url(self, account=None, workspace=None):
        return reverse(
            "paper_trading:strategy-link-list-create",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "account_id": (account or self.account).id,
            },
        )

    def detail_url(self, link=None, account=None, workspace=None):
        return reverse(
            "paper_trading:strategy-link-detail",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "account_id": (account or self.account).id,
                "link_id": (link or self.link).id,
            },
        )

    def payload(self, **overrides):
        data = {
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "quantity": "5",
            "parameters": {"window": 4},
        }
        data.update(overrides)
        return data

    def create(self, user=None, payload=None, account=None):
        self.client.force_authenticate(user=user or self.member)
        return self.client.post(
            self.list_url(account=account),
            payload or self.payload(),
            format="json",
        )

    def test_member_creates_link_and_viewer_can_read(self):
        response = self.create()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["strategy_name"], "Momentum")
        self.assertEqual(response.data["version_number"], 1)
        self.assertEqual(response.data["instrument_symbol"], "BTCUSDT")
        self.assertEqual(response.data["is_active"], True)
        self.assertEqual(response.data["last_candle_at"], "2025-01-01T02:00:00Z")
        self.assertEqual(response.data["parameters"], {"window": 4})
        self.link = PaperStrategyLink.objects.get()

        self.client.force_authenticate(user=self.viewer)
        listing = self.client.get(self.list_url())
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data), 1)
        detail = self.client.get(self.detail_url())
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["id"], str(self.link.id))

    def test_viewer_cannot_create_update_or_delete(self):
        self.link = self.make_link()
        self.client.force_authenticate(user=self.viewer)

        self.assertEqual(self.create(user=self.viewer).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.patch(
                self.detail_url(), {"is_active": False}, format="json"
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.delete(self.detail_url()).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_non_member_gets_404(self):
        self.link = self.make_link()
        self.client.force_authenticate(user=self.outsider)

        self.assertEqual(self.client.get(self.list_url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.detail_url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.create(user=self.outsider).status_code, status.HTTP_404_NOT_FOUND)

    def test_foreign_account_link_and_version_are_not_reachable(self):
        other = create_workspace(name="Other", owner=self.outsider)
        foreign_account = create_account(workspace=other, name="Foreign")
        foreign_strategy = create_strategy(workspace=other, name="Foreign")
        foreign_version = add_strategy_version(strategy=foreign_strategy, code="x = 1\n")
        foreign_link = create_strategy_link(
            account=foreign_account,
            strategy_version=foreign_version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=1,
        )
        self.link = foreign_link

        response = self.create(payload=self.payload(version_id=str(foreign_version.id)))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        # A member cannot use another workspace id with their own account.
        self.assertEqual(
            self.create(account=foreign_account).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.client.force_authenticate(user=self.member)
        self.assertEqual(
            self.client.get(self.detail_url(workspace=other)).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_bad_payload_and_duplicate_return_400(self):
        self.assertEqual(
            self.create(payload=self.payload(quantity="0")).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.create(payload=self.payload(timeframe="2h")).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.create(
                payload=self.payload(instrument_id="00000000-0000-0000-0000-000000000000")
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.create(payload=self.payload(parameters=["bad"])).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(self.create().status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.create().status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_updates_link_pauses_trading_and_deletes(self):
        self.link = self.make_link()
        add_candle(self.instrument, 105, hour=3)
        timestamp = START + timedelta(hours=3)
        self.client.force_authenticate(user=self.member)

        paused = self.client.patch(
            self.detail_url(),
            {"is_active": False, "quantity": "7"},
            format="json",
        )
        self.assertEqual(paused.status_code, status.HTTP_200_OK)
        self.assertEqual(paused.data["is_active"], False)
        self.assertEqual(paused.data["quantity"], "7.000000000000")

        runner = SequenceRunner([1])
        self.assertEqual(
            process_new_candles(
                instrument=self.instrument,
                timeframe="1h",
                timestamps=[timestamp],
                runner=runner,
            ),
            0,
        )
        self.assertEqual(PaperOrder.objects.count(), 0)

        deleted = self.client.delete(self.detail_url())
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(PaperStrategyLink.objects.count(), 0)
        self.assertTrue(
            AuditLog.objects.filter(action="paper_strategy_link.deleted").exists()
        )
