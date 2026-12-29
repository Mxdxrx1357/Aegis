"""Tests for the unified event journal and deterministic replay (P0-A)."""

import json
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import F
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.journal.models import JournalEvent
from apps.journal.replay import (
    canonical_event,
    canonical_json,
    compare_journal_to_database,
    load_events,
    replay_events,
    replay_journal,
)
from apps.journal.services import (
    correlation_id_for,
    mark_event,
    record_event,
    record_event_once,
)
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.paper_trading.models import (
    PaperAccount,
    PaperLedgerEntry,
    PaperOrder,
    PaperStrategyLink,
)
from apps.paper_trading.services import (
    adjust_account_cash,
    cancel_order,
    create_account,
    create_strategy_link,
    place_order,
    process_new_candles,
    process_pending_orders,
    reset_account,
)
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import add_candle, make_instrument

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


class JournalBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="journal@example.com")
        self.workspace = create_workspace(name="Journal Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def account_events(self):
        return list(
            JournalEvent.objects.filter(
                workspace=self.workspace, payload__account_id=str(self.account.id)
            ).order_by("id")
        )


class JournalRecordingTests(JournalBaseTests):
    def test_account_creation_journals_initial_deposit(self):
        events = self.account_events()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.event_type, "ledger.entry.recorded")
        self.assertEqual(event.source, "paper_trading")
        self.assertEqual(event.schema_version, 1)
        self.assertEqual(event.aggregate_type, "paper_account")
        self.assertEqual(event.aggregate_id, str(self.account.id))
        self.assertEqual(event.payload["entry_type"], "initial_deposit")
        self.assertEqual(event.payload["amount"], "10000")
        self.assertEqual(event.payload["balance_after"], "10000")
        self.assertEqual(event.processing_status, "recorded")
        self.assertIsNotNone(event.received_at)
        self.assertIsNotNone(event.occurred_at)

    def test_market_order_records_full_correlated_chain(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertIsNotNone(order.correlation_id)
        replay = replay_journal(account=self.account)
        self.assertEqual(replay.event_count, 10)
        self.assertEqual(len(replay.digest), 64)

        correlated = load_events(account=self.account, correlation_id=order.correlation_id)
        self.assertEqual(
            [event.event_type for event in correlated],
            [
                "risk.decision",
                "order.created",
                "order.validated",
                "order.submitted",
                "order.acknowledged",
                "risk.decision",
                "ledger.entry.recorded",
                "fill.recorded",
                "order.filled",
            ],
        )
        placement, fill = [event for event in correlated if event.event_type == "risk.decision"]
        self.assertEqual(placement.payload["stage"], "placement")
        self.assertEqual(placement.payload["outcome"], "allowed")
        self.assertEqual(fill.payload["stage"], "fill")
        self.assertEqual(fill.payload["outcome"], "allowed")
        fill_event = next(event for event in correlated if event.event_type == "fill.recorded")
        self.assertEqual(fill_event.payload["quantity"], "1")
        self.assertEqual(fill_event.payload["price"], "100")
        self.assertEqual(fill_event.payload["fill_id"], str(order.fills.get().id))
        self.assertTrue(all(event.workspace_id == self.workspace.id for event in correlated))

        state = replay.order_states[str(order.id)]
        self.assertEqual(state["status"], "filled")
        self.assertEqual(state["filled_quantity"], Decimal("1"))
        self.assertEqual(state["fill_count"], 1)
        self.assertEqual(state["correlation_id"], str(order.correlation_id))
        account_state = replay.account_states[str(self.account.id)]
        self.account.refresh_from_db()
        self.assertEqual(account_state["cash"], self.account.cash)
        self.assertEqual(
            account_state["ledger_entries"],
            PaperLedgerEntry.objects.filter(account=self.account).count(),
        )
        result = compare_journal_to_database(account=self.account)
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["orders_checked"], 1)
        self.assertEqual(result["accounts_checked"], 1)

    def test_partial_fill_pending_cancel_and_adjustment_stay_consistent(self):
        self.account.volume_limit_pct = Decimal("50")
        self.account.save(update_fields=["volume_limit_pct"])

        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(order.status, PaperOrder.Status.PARTIALLY_FILLED)
        process_pending_orders(account=self.account)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.count(), 2)

        pending = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("80"),
        )
        self.assertEqual(pending.status, PaperOrder.Status.PENDING)
        cancel_order(account=self.account, order=pending, actor=self.user)
        adjust_account_cash(
            account=self.account, amount=Decimal("50"), reason="Top up", actor=self.user
        )

        result = compare_journal_to_database(account=self.account)
        self.assertTrue(result["ok"], result["issues"])
        replay = replay_journal(account=self.account)
        filled_state = replay.order_states[str(order.id)]
        self.assertEqual(filled_state["status"], "filled")
        self.assertEqual(filled_state["filled_quantity"], Decimal("1"))
        self.assertEqual(filled_state["fill_count"], 2)
        pending_state = replay.order_states[str(pending.id)]
        self.assertEqual(pending_state["status"], "cancelled")
        self.assertEqual(pending_state["filled_quantity"], Decimal("0"))

    def test_blocked_order_records_risk_decision_without_order_events(self):
        self.account.max_order_value = Decimal("50")
        self.account.save(update_fields=["max_order_value"])
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        events = [event for event in self.account_events() if event.event_type == "risk.decision"]
        self.assertEqual(len(events), 1)
        decision = events[0]
        self.assertEqual(decision.payload["stage"], "placement")
        self.assertEqual(decision.payload["outcome"], "blocked")
        self.assertTrue(decision.payload["reasons"])
        self.assertIsNone(decision.payload["order_id"])
        self.assertFalse(
            JournalEvent.objects.filter(
                workspace=self.workspace, event_type__startswith="order."
            ).exists()
        )
        self.assertEqual(PaperOrder.objects.filter(account=self.account).count(), 0)
        self.assertTrue(compare_journal_to_database(account=self.account)["ok"])

    def test_record_event_is_idempotent_and_append_only(self):
        first, created = record_event_once(
            event_type="test.ping",
            source="tests",
            event_key="ping-1",
            payload={"n": 1},
        )
        second, created_again = record_event_once(
            event_type="test.ping",
            source="tests",
            event_key="ping-1",
            payload={"n": 999},
        )
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.event_id, second.event_id)
        self.assertEqual(JournalEvent.objects.filter(event_type="test.ping").count(), 1)
        self.assertEqual(first.payload, {"n": 1})

        other = record_event(event_type="test.pong", source="tests", event_key="ping-1")
        self.assertNotEqual(other.pk, first.pk)

        explicit = record_event(
            event_type="test.explicit", source="tests", event_id=first.event_id
        )
        self.assertEqual(explicit.pk, first.pk)

        first.event_type = "test.changed"
        with self.assertRaises(ValueError):
            first.save()
        with self.assertRaises(ValueError):
            first.delete()

        mark_event(first, JournalEvent.ProcessingStatus.PROCESSED)
        first.refresh_from_db()
        self.assertEqual(first.processing_status, "processed")
        self.assertIsNotNone(first.processed_at)
        mark_event(first, JournalEvent.ProcessingStatus.FAILED, error="boom")
        first.refresh_from_db()
        self.assertEqual(first.error, "boom")

        with self.assertRaises(ValueError):
            record_event(
                event_type="test.bad", source="tests", occurred_at=datetime(2025, 1, 1)
            )
        with self.assertRaises(ValueError):
            record_event(event_type="test.bad", source="tests", correlation_id="not-a-uuid")
        with self.assertRaises(ValueError):
            record_event(event_type="", source="tests")
        with self.assertRaises(ValueError):
            mark_event(first, "unknown")

    def test_payload_conversion_is_canonical_json_safe(self):
        event = record_event(
            event_type="test.types",
            source="tests",
            event_key="types-1",
            payload={
                "price": Decimal("100.5000"),
                "when": START,
                "id": self.account.id,
                "nested": [Decimal("0"), {"qty": Decimal("1.25")}],
            },
        )
        self.assertEqual(event.payload["price"], "100.5")
        self.assertEqual(event.payload["when"], "2025-01-01T00:00:00Z")
        self.assertEqual(event.payload["id"], str(self.account.id))
        self.assertEqual(event.payload["nested"], ["0", {"qty": "1.25"}])


class JournalReplayTests(JournalBaseTests):
    def _place_scenario(self):
        first = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        pending = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("150"),
        )
        second = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("1"),
        )
        return first, pending, second

    def test_replay_is_deterministic_and_independent_of_input_order(self):
        self._place_scenario()
        replay = replay_journal(account=self.account)
        again = replay_journal(account=self.account)
        self.assertEqual(replay.digest, again.digest)
        self.assertEqual(replay.summary(), again.summary())

        events = load_events(account=self.account)
        shuffled = replay_events(list(reversed(events)))
        self.assertEqual(shuffled.digest, replay.digest)
        self.assertEqual(shuffled.summary(), replay.summary())

        lines = [canonical_json(canonical_event(event)) for event in events]
        self.assertEqual(len(lines), len(set(lines)))
        self.assertTrue(all(isinstance(line, str) for line in lines))

    def test_compare_detects_tampered_state_and_tampered_journal(self):
        first, pending, second = self._place_scenario()
        self.assertTrue(compare_journal_to_database(account=self.account)["ok"])
        original_digest = replay_journal(account=self.account).digest

        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=F("cash") + Decimal("1")
        )
        result = compare_journal_to_database(account=self.account)
        self.assertFalse(result["ok"])
        self.assertIn("cash_mismatch", [issue["code"] for issue in result["issues"]])

        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=F("cash") - Decimal("1")
        )
        fill_event = JournalEvent.objects.get(
            event_type="fill.recorded",
            payload__order_id=str(first.id),
        )
        payload = dict(fill_event.payload)
        payload["quantity"] = "2"
        JournalEvent.objects.filter(pk=fill_event.pk).update(payload=payload)
        result = compare_journal_to_database(account=self.account)
        codes = [issue["code"] for issue in result["issues"]]
        self.assertFalse(result["ok"])
        self.assertIn("filled_quantity_mismatch", codes)
        self.assertNotEqual(replay_journal(account=self.account).digest, original_digest)

    def test_compare_detects_unjournaled_and_missing_orders(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        unjournaled = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            status=PaperOrder.Status.PENDING,
        )
        result = compare_journal_to_database(account=self.account)
        self.assertFalse(result["ok"])
        self.assertIn("order_not_journaled", [issue["code"] for issue in result["issues"]])

        PaperOrder.objects.filter(pk__in=[order.pk, unjournaled.pk]).delete()
        result = compare_journal_to_database(account=self.account)
        self.assertIn("journal_order_missing", [issue["code"] for issue in result["issues"]])

    def test_compare_detects_missing_fill_row(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        order.fills.all().delete()
        result = compare_journal_to_database(account=self.account)
        codes = [issue["code"] for issue in result["issues"]]
        self.assertIn("filled_quantity_mismatch", codes)
        self.assertIn("fill_count_mismatch", codes)

    def test_reset_account_clears_replayed_order_state_and_restarts_cash(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        reset_account(account=self.account, actor=self.user)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, self.account.initial_cash)
        after_reset = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        self.account.refresh_from_db()
        replay = replay_journal(account=self.account)
        self.assertNotIn(str(order.id), replay.order_states)
        self.assertIn(str(after_reset.id), replay.order_states)
        state = replay.account_states[str(self.account.id)]
        self.assertEqual(state["cash"], self.account.cash)
        self.assertEqual(state["ledger_entries"], 2)
        result = compare_journal_to_database(account=self.account)
        self.assertTrue(result["ok"], result["issues"])

    def test_strategy_signal_and_order_share_deterministic_correlation(self):
        add_candle(self.instrument, 100, hour=1)
        add_candle(self.instrument, 101, hour=2)
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        PaperStrategyLink.objects.filter(pk=link.pk).update(
            last_candle_at=START + timedelta(hours=1)
        )
        link.refresh_from_db()
        candle_at = START + timedelta(hours=2)
        runner = FakeStrategyRunner(signals=[0, 0, 1])
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[candle_at],
            runner=runner,
        )
        self.assertEqual(processed, 1)
        order = PaperOrder.objects.get(source_link=link, source_candle_at=candle_at)
        expected_correlation = correlation_id_for("paper-link", link.pk, candle_at.isoformat())
        self.assertEqual(order.correlation_id, expected_correlation)
        self.assertEqual(order.correlation_id, correlation_id_for("paper-link", link.pk, candle_at.isoformat()))

        signal_events = JournalEvent.objects.filter(
            event_type="strategy.signal", correlation_id=expected_correlation
        )
        self.assertEqual(signal_events.count(), 1)
        signal_payload = signal_events.get().payload
        self.assertEqual(signal_payload["link_id"], str(link.id))
        self.assertEqual(signal_payload["strategy_version_id"], str(version.id))
        self.assertEqual(signal_payload["signal"], 1)
        self.assertEqual(signal_payload["target_quantity"], "1")
        self.assertEqual(signal_payload["held_quantity"], "0")
        self.assertEqual(signal_payload["last_price"], 101.0)
        self.assertEqual(signal_events.get().occurred_at, candle_at)

        correlated = load_events(
            workspace=self.workspace, correlation_id=expected_correlation
        )
        types = [event.event_type for event in correlated]
        self.assertEqual(types[0], "strategy.signal")
        self.assertIn("order.filled", types)
        self.assertIn("fill.recorded", types)
        self.assertIn("risk.decision", types)
        replay = replay_events(correlated)
        self.assertEqual(replay.order_states[str(order.id)]["status"], "filled")

        before = JournalEvent.objects.count()
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[candle_at],
            runner=runner,
        )
        self.assertEqual(JournalEvent.objects.count(), before)
        self.assertEqual(
            PaperOrder.objects.filter(source_link=link, source_candle_at=candle_at).count(), 1
        )
        result = compare_journal_to_database(account=self.account)
        self.assertTrue(result["ok"], result["issues"])

    def test_market_ingestion_journals_effective_batches_and_revisions(self):
        start = datetime(2025, 2, 1, tzinfo=dt_timezone.utc)
        records = [
            CandleRecord(
                timestamp=start + timedelta(hours=index),
                open=Decimal("100"),
                high=Decimal("101"),
                low=Decimal("99"),
                close=Decimal("100"),
                volume=Decimal("5"),
            )
            for index in range(2)
        ]
        first = ingest_candles(
            instrument=self.instrument, timeframe="1h", records=records, source="binance"
        )
        self.assertEqual(first.inserted, 2)
        market_events = JournalEvent.objects.filter(event_type="market.candles.ingested")
        self.assertEqual(market_events.count(), 1)
        event = market_events.get()
        self.assertIsNone(event.workspace_id)
        self.assertEqual(event.source, "markets")
        self.assertEqual(event.aggregate_type, "market_instrument")
        self.assertEqual(event.aggregate_id, str(self.instrument.id))
        self.assertEqual(event.occurred_at, start + timedelta(hours=1))
        self.assertEqual([bar["action"] for bar in event.payload["bars"]], ["inserted", "inserted"])
        self.assertEqual(event.payload["inserted"], 2)
        self.assertEqual(event.payload["bars"][0]["close"], "100")
        self.assertEqual(event.payload["bars"][0]["timestamp"], "2025-02-01T00:00:00Z")

        digest_before = replay_journal(event_types=["market.candles.ingested"]).digest
        ingest_candles(
            instrument=self.instrument, timeframe="1h", records=records, source="binance"
        )
        self.assertEqual(market_events.count(), 1)

        revised_records = [
            CandleRecord(
                timestamp=start,
                open=Decimal("100"),
                high=Decimal("102"),
                low=Decimal("99"),
                close=Decimal("101"),
                volume=Decimal("6"),
            )
        ]
        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=revised_records,
            source="binance",
        )
        self.assertEqual(result.revised, 1)
        self.assertEqual(market_events.count(), 2)
        revised_event = market_events.order_by("-id").first()
        self.assertEqual(revised_event.payload["revised"], 1)
        self.assertEqual([bar["action"] for bar in revised_event.payload["bars"]], ["revised"])
        self.assertEqual(revised_event.payload["bars"][0]["revision"], 2)
        self.assertEqual(revised_event.payload["bars"][0]["close"], "101")
        digest_after = replay_journal(event_types=["market.candles.ingested"]).digest
        self.assertNotEqual(digest_before, digest_after)


class JournalCommandTests(JournalBaseTests):
    def test_command_replays_json_and_scopes_by_correlation(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        out = StringIO()
        call_command("replay_journal", account=str(self.account.id), stdout=out)
        text = out.getvalue()
        self.assertIn("digest:", text)
        self.assertIn("events: 10", text)

        out = StringIO()
        call_command(
            "replay_journal", account=str(self.account.id), json=True, stdout=out
        )
        summary = json.loads(out.getvalue())
        expected = replay_journal(account=self.account)
        self.assertEqual(summary["digest"], expected.digest)
        self.assertEqual(summary["event_count"], expected.event_count)

        out = StringIO()
        call_command(
            "replay_journal",
            account=str(self.account.id),
            correlation=str(order.correlation_id),
            json=True,
            stdout=out,
        )
        correlated = json.loads(out.getvalue())
        self.assertEqual(correlated["event_count"], 9)
        self.assertEqual(correlated["orders"][str(order.id)]["status"], "filled")

    def test_command_verify_exits_nonzero_on_mismatch(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        out = StringIO()
        call_command(
            "replay_journal", account=str(self.account.id), verify=True, stdout=out
        )
        self.assertIn("verified: True", out.getvalue())

        PaperAccount.objects.filter(pk=self.account.pk).update(cash=Decimal("1"))
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command(
                "replay_journal",
                account=str(self.account.id),
                verify=True,
                json=True,
                stdout=out,
            )
        result = json.loads(out.getvalue())
        self.assertFalse(result["ok"])
        self.assertIn("cash_mismatch", [issue["code"] for issue in result["issues"]])

        with self.assertRaises(CommandError):
            call_command("replay_journal", workspace="not-a-uuid", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command(
                "replay_journal",
                account=str(self.account.id),
                verify=True,
                correlation=str(self.account.id),
                stdout=StringIO(),
            )