"""Fault-injection matrix and endurance recovery-equivalence tests (P0-C).

Two proof suites show that failures inside the trading loop are survivable:

* the fault matrix breaks the journal write of each order-chain event in
  turn. The business transaction must roll back completely, one retry must
  succeed, and journal replay, compare_journal_to_database and reconciliation
  must agree afterwards.
* the endurance run drives 36 bars through a reference environment and a
  fault-injected environment (separate workspaces, accounts and instruments).
  Every failure class is injected twice on order-producing bars: a strategy
  sandbox error, a strategy.signal journal failure, a crash around
  place_order, a crash after the order committed but before the link was
  finished, and a fill.recorded journal failure inside the order
  transaction. After every bar both environments must have the same orders,
  fills, ledger, cash and risk decisions; at the end both must reconcile,
  compare cleanly against the journal and replay deterministically.

A third suite proves that a scheduled job that fails after doing part of its
work backs off, does not duplicate the completed part, and finishes the rest
on its next attempt.
"""

from collections import Counter
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.journal import services as journal_services
from apps.journal.models import JournalEvent
from apps.journal.replay import (
    compare_journal_to_database,
    load_events,
    replay_journal,
)
from apps.markets.models import Candle
from apps.paper_trading import services as paper_services
from apps.paper_trading.integrity import evaluate_paper_reconciliation
from apps.paper_trading.models import (
    PaperAccount,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperRiskDecision,
    PaperStrategyLink,
)
from apps.paper_trading.services import (
    SANDBOX_FAILURE_MESSAGE,
    create_account,
    create_strategy_link,
    held_quantity,
    place_order,
    process_new_candles,
    reconcile_paper_account,
)
from apps.paper_trading.tasks import catch_up_paper_strategy_links
from apps.strategies.runner import FakeStrategyRunner, StrategySandboxError
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.jobs import FAILED, SUCCEEDED, run_scheduled_job
from apps.workspaces.models import Alert, ScheduledJobRun
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import make_instrument

START = datetime(2025, 3, 1, tzinfo=dt_timezone.utc)
TIMEFRAME = "1h"
LINK_QUANTITY = 2
SIGNALS = [1, 1, 0, -1, 0, 1, 0, 1, 1, -1, 0, -1] * 3
BAR_COUNT = len(SIGNALS)
PRICES = [Decimal(100 + ((index * 7) % 11)) for index in range(BAR_COUNT)]

ORDER_CHAIN_EVENTS = [
    "order.created",
    "order.validated",
    "order.submitted",
    "order.acknowledged",
    "ledger.entry.recorded",
    "fill.recorded",
    "order.filled",
]


def order_bar_indexes(signals):
    """Return the bars whose signal changes the target position (link size 2)."""
    position = 0
    bars = []
    for index, signal in enumerate(signals):
        target = LINK_QUANTITY * signal
        if target != position:
            bars.append(index)
        position = target
    return bars


class ScriptedRunner:
    """Strategy runner returning a fixed per-bar signal schedule.

    The request prices always cover bars 0..n of the bar being processed, so
    the last price index identifies the bar. The runner returns the schedule
    prefix with the bar's signal last and can raise a sandbox error on chosen
    bars. Output is validated through FakeStrategyRunner, so a wrong signal
    count fails the test instead of silently passing.
    """

    def __init__(self, signals, *, fail_bars=()):
        self.signals = list(signals)
        self.fail_bars = set(fail_bars)
        self.calls = []

    def run(self, request):
        bar = len(request.prices) - 1
        self.calls.append(bar)
        if bar in self.fail_bars:
            raise StrategySandboxError("injected sandbox failure")
        signals = self.signals[: len(request.prices)]
        return FakeStrategyRunner(signals=signals).run(request)


class PaperEnvironment:
    """One isolated workspace, account, instrument, strategy link and runner."""

    def __init__(self, *, label, symbol):
        self.label = label
        self.user = User.objects.create_user(email=f"{label}@faults.example.com")
        self.workspace = create_workspace(name=f"{label} Desk", owner=self.user)
        self.instrument = make_instrument(
            symbol=symbol, exchange=f"EX-{label.upper()}"
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name=f"{label} Script")
        self.version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            quantity=Decimal(LINK_QUANTITY),
            created_by=self.user,
        )
        self.runner = ScriptedRunner(SIGNALS)
        self.timestamps = [START + timedelta(hours=index) for index in range(BAR_COUNT)]

    def add_candle(self, index):
        close = PRICES[index]
        return Candle.objects.create(
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            timestamp=self.timestamps[index],
            open=close,
            high=close,
            low=close,
            close=close,
            volume=Decimal("1"),
        )

    def process(self, index, *, stale=False):
        timestamps = [self.timestamps[index]]
        if stale:
            with patch.object(paper_services, "PROCESSING_STALE_AFTER", timedelta(0)):
                return process_new_candles(
                    instrument=self.instrument,
                    timeframe=TIMEFRAME,
                    timestamps=timestamps,
                    runner=self.runner,
                )
        return process_new_candles(
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            timestamps=timestamps,
            runner=self.runner,
        )

    def refresh_account(self):
        self.account.refresh_from_db()
        return self.account

    def refresh_link(self):
        self.link.refresh_from_db()
        return self.link


def env_signature(env):
    """Return the business state that must not depend on injected faults."""
    account = PaperAccount.objects.get(pk=env.account.pk)
    orders = list(
        PaperOrder.objects.filter(account=account)
        .prefetch_related("events", "fills")
        .order_by("source_candle_at", "created_at", "id")
    )
    order_decisions = {}
    for order_id, stage, outcome in PaperRiskDecision.objects.filter(
        account=account, order__isnull=False
    ).values_list("order_id", "stage", "outcome"):
        order_decisions.setdefault(str(order_id), []).append((stage, outcome))
    order_rows = []
    for order in orders:
        fills = sorted(order.fills.all(), key=lambda fill: (fill.filled_at, str(fill.id)))
        order_rows.append(
            {
                "candle_at": (
                    order.source_candle_at.isoformat()
                    if order.source_candle_at
                    else ""
                ),
                "side": order.side,
                "order_type": order.order_type,
                "quantity": str(order.quantity),
                "status": order.status,
                "filled_quantity": str(
                    sum((fill.quantity for fill in fills), Decimal("0"))
                ),
                "fills": [
                    (str(fill.quantity), str(fill.price), str(fill.fee))
                    for fill in fills
                ],
                "events": list(
                    order.events.order_by("sequence").values_list(
                        "event_type", flat=True
                    )
                ),
                "risk_decisions": sorted(order_decisions.get(str(order.id), [])),
            }
        )
    ledger_rows = [
        tuple(
            str(value) if isinstance(value, Decimal) else value for value in row
        )
        for row in PaperLedgerEntry.objects.filter(account=account)
        .order_by("sequence")
        .values_list(
            "sequence",
            "entry_type",
            "amount",
            "balance_after",
            "fee",
            "quantity",
            "price",
        )
    ]
    return {
        "cash": str(account.cash),
        "peak_equity": str(account.peak_equity),
        "held": str(held_quantity(account, env.instrument)),
        "orders": order_rows,
        "ledger": ledger_rows,
    }


def journal_event_counts(workspace):
    return dict(
        Counter(
            JournalEvent.objects.filter(workspace=workspace).values_list(
                "event_type", flat=True
            )
        )
    )


class JournalHookFaultMatrixTests(TestCase):
    """Break each journal write of one market order and prove clean recovery."""

    def test_each_order_chain_journal_failure_rolls_back_and_retry_succeeds(self):
        for position, target in enumerate(ORDER_CHAIN_EVENTS):
            with self.subTest(event_type=target):
                env = PaperEnvironment(
                    label=f"matrix{position}", symbol=f"M{position}USDT"
                )
                env.add_candle(0)
                account = env.account
                original = journal_services.record_event
                attempts = []

                def flaky(*args, **kwargs):
                    event_type = kwargs.get("event_type")
                    if event_type == target:
                        attempts.append(event_type)
                        raise RuntimeError(f"injected journal failure for {target}")
                    return original(*args, **kwargs)

                with patch.object(journal_services, "record_event", flaky):
                    with self.assertRaises(RuntimeError):
                        place_order(
                            account=account,
                            instrument=env.instrument,
                            side="buy",
                            quantity=Decimal("1"),
                        )
                self.assertEqual(attempts, [target])

                # The whole order transaction rolled back: no order, fill,
                # trade ledger entry, order event or order-linked decision.
                self.assertEqual(PaperOrder.objects.filter(account=account).count(), 0)
                self.assertEqual(
                    PaperFill.objects.filter(order__account=account).count(), 0
                )
                self.assertEqual(
                    PaperLedgerEntry.objects.filter(account=account).count(), 1
                )
                self.assertEqual(
                    PaperRiskDecision.objects.filter(
                        account=account, order__isnull=False
                    ).count(),
                    0,
                )
                account.refresh_from_db()
                self.assertEqual(account.cash, Decimal("10000"))
                self.assertEqual(held_quantity(account, env.instrument), Decimal("0"))
                counts = journal_event_counts(env.workspace)
                self.assertEqual(
                    counts, {"ledger.entry.recorded": 1, "risk.decision": 1}
                )

                # The placement risk decision was written before the order
                # transaction and survives as the only orphan decision. Its
                # correlation chain holds nothing else.
                orphan = PaperRiskDecision.objects.get(
                    account=account, order__isnull=True
                )
                self.assertEqual(orphan.stage, PaperRiskDecision.Stage.PLACEMENT)
                self.assertEqual(orphan.outcome, PaperRiskDecision.Outcome.ALLOWED)
                orphan_event = JournalEvent.objects.get(
                    event_type="risk.decision",
                    workspace=env.workspace,
                    aggregate_id=str(orphan.id),
                )
                orphan_events = load_events(
                    account=account, correlation_id=orphan_event.correlation_id
                )
                self.assertEqual(
                    [event.event_type for event in orphan_events], ["risk.decision"]
                )

                # One retry without the fault succeeds with a complete chain.
                order = place_order(
                    account=account,
                    instrument=env.instrument,
                    side="buy",
                    quantity=Decimal("1"),
                )
                self.assertEqual(order.status, PaperOrder.Status.FILLED)
                self.assertEqual(
                    list(
                        order.events.order_by("sequence").values_list(
                            "event_type", flat=True
                        )
                    ),
                    ["created", "validated", "submitted", "acknowledged", "filled"],
                )
                correlated = load_events(
                    account=account, correlation_id=order.correlation_id
                )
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
                account.refresh_from_db()
                self.assertEqual(held_quantity(account, env.instrument), Decimal("1"))
                self.assertEqual(PaperOrder.objects.filter(account=account).count(), 1)
                self.assertEqual(
                    PaperFill.objects.filter(order__account=account).count(), 1
                )
                self.assertEqual(
                    PaperLedgerEntry.objects.filter(account=account).count(), 2
                )
                replay = replay_journal(account=account)
                self.assertEqual(replay.anomalies, [])
                state = replay.order_states[str(order.id)]
                self.assertEqual(state["status"], PaperOrder.Status.FILLED)
                self.assertEqual(
                    replay.account_states[str(account.id)]["cash"], account.cash
                )
                comparison = compare_journal_to_database(account=account)
                self.assertTrue(comparison["ok"], comparison["issues"])
                reconciliation = reconcile_paper_account(account)
                self.assertTrue(reconciliation["ok"], reconciliation["issues"])
                report = evaluate_paper_reconciliation(workspace=env.workspace)
                self.assertTrue(report["ok"], report["accounts"])


class EnduranceRecoveryTests(TestCase):
    """36 bars: a clean reference run against a fault-injected run."""

    # Fault bars are order-producing bars of the scripted signal schedule.
    # Every fault class appears twice; the last bar is always clean.
    FAULTS = {
        2: "sandbox",
        5: "signal_journal",
        9: "place_order",
        12: "finish_link",
        16: "fill_journal",
        19: "sandbox",
        23: "signal_journal",
        27: "place_order",
        30: "finish_link",
        34: "fill_journal",
    }

    def setUp(self):
        self.reference = PaperEnvironment(label="reference", symbol="REFUSDT")
        self.faulty = PaperEnvironment(label="faulty", symbol="FLTUSDT")

    def test_schedule_targets_order_bars_and_covers_every_fault_twice(self):
        producing = order_bar_indexes(SIGNALS)
        self.assertEqual(len(producing), 30)
        self.assertTrue(set(self.FAULTS) <= set(producing))
        self.assertEqual(
            Counter(self.FAULTS.values()),
            {
                "sandbox": 2,
                "signal_journal": 2,
                "place_order": 2,
                "finish_link": 2,
                "fill_journal": 2,
            },
        )
        self.assertNotIn(BAR_COUNT - 1, self.FAULTS)

    def failing_record_event(self, event_type):
        original = journal_services.record_event
        calls = []

        def wrapper(*args, **kwargs):
            target = kwargs.get("event_type", args[0] if args else None)
            calls.append(target)
            if target == event_type:
                raise RuntimeError(f"injected journal failure for {event_type}")
            return original(*args, **kwargs)

        return wrapper

    def assert_claimed_unfinished(self, env, index):
        link = PaperStrategyLink.objects.get(pk=env.link.pk)
        self.assertEqual(link.processing_candle_at, env.timestamps[index])
        self.assertIsNotNone(link.processing_started_at)
        self.assertLess(link.last_candle_at, env.timestamps[index])

    def apply_fault(self, index, fault):
        """Inject one fault on the faulty environment, recover, and return
        the expected extra risk.decision events left by rolled-back attempts."""
        env = self.faulty
        timestamp = env.timestamps[index]
        if fault == "sandbox":
            env.runner.fail_bars.add(index)
            self.assertEqual(env.process(index), 1)
            link = env.refresh_link()
            self.assertIsNone(link.processing_candle_at)
            self.assertIsNone(link.processing_started_at)
            self.assertEqual(link.retry_count, 1)
            self.assertEqual(link.last_error, SANDBOX_FAILURE_MESSAGE)
            self.assertEqual(link.last_candle_at, env.timestamps[index - 1])
            self.assertEqual(link.last_signal, SIGNALS[index - 1])
            self.assertTrue(
                Alert.objects.filter(
                    workspace=env.workspace,
                    source_type="paper_strategy_link",
                    source_id=str(link.pk),
                    is_resolved=False,
                ).exists()
            )

            env.runner.fail_bars.discard(index)
            calls_before = len(env.runner.calls)
            self.assertEqual(env.process(index), 1)
            self.assertEqual(env.runner.calls[calls_before:], [index])
            return 0

        if fault == "signal_journal":
            flaky = self.failing_record_event("strategy.signal")
            with patch.object(journal_services, "record_event", flaky):
                with self.assertRaises(RuntimeError):
                    env.process(index)
            self.assert_claimed_unfinished(env, index)
            self.assertFalse(
                PaperOrder.objects.filter(
                    source_link=env.link, source_candle_at=timestamp
                ).exists()
            )
            calls_before = len(env.runner.calls)
            self.assertEqual(env.process(index, stale=True), 1)
            self.assertEqual(env.runner.calls[calls_before:], [index])
            return 0

        if fault == "place_order":
            calls_at_fault = len(env.runner.calls)
            with patch.object(
                paper_services,
                "place_order",
                side_effect=RuntimeError("injected place_order failure"),
            ):
                with self.assertRaises(RuntimeError):
                    env.process(index)
            self.assert_claimed_unfinished(env, index)
            # The strategy ran and its signal was journaled before
            # place_order was reached and failed.
            self.assertEqual(env.runner.calls[calls_at_fault:], [index])
            self.assertFalse(
                PaperOrder.objects.filter(
                    source_link=env.link, source_candle_at=timestamp
                ).exists()
            )
            self.assertEqual(
                JournalEvent.objects.filter(
                    event_type="strategy.signal",
                    workspace=env.workspace,
                    event_key=f"link:{env.link.id}:candle:{timestamp.isoformat()}",
                ).count(),
                1,
            )
            calls_before = len(env.runner.calls)
            self.assertEqual(env.process(index, stale=True), 1)
            # place_order failed before the order existed, so the retry has
            # to run the strategy again for the bar; the repeated signal
            # event is idempotent and no new event is added.
            self.assertEqual(env.runner.calls[calls_before:], [index])
            self.assertEqual(env.runner.calls[calls_at_fault:], [index, index])
            self.assertEqual(
                JournalEvent.objects.filter(
                    event_type="strategy.signal",
                    workspace=env.workspace,
                    event_key=f"link:{env.link.id}:candle:{timestamp.isoformat()}",
                ).count(),
                1,
            )
            return 0

        if fault == "finish_link":
            with patch.object(
                paper_services,
                "_finish_link_candle",
                side_effect=RuntimeError("injected finish_link failure"),
            ):
                with self.assertRaises(RuntimeError):
                    env.process(index)
            self.assert_claimed_unfinished(env, index)
            # The order committed before the crash; only the link is behind.
            order = PaperOrder.objects.get(
                source_link=env.link, source_candle_at=timestamp
            )
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            calls_before = len(env.runner.calls)
            self.assertEqual(env.process(index, stale=True), 1)
            # The existing-order shortcut finishes the bar without rerunning
            # the strategy and without a second order.
            self.assertEqual(env.runner.calls[calls_before:], [])
            self.assertEqual(
                PaperOrder.objects.filter(
                    source_link=env.link, source_candle_at=timestamp
                ).count(),
                1,
            )
            return 0

        if fault == "fill_journal":
            flaky = self.failing_record_event("fill.recorded")
            with patch.object(journal_services, "record_event", flaky):
                with self.assertRaises(RuntimeError):
                    env.process(index)
            self.assert_claimed_unfinished(env, index)
            self.assertFalse(
                PaperOrder.objects.filter(
                    source_link=env.link, source_candle_at=timestamp
                ).exists()
            )
            calls_before = len(env.runner.calls)
            self.assertEqual(env.process(index, stale=True), 1)
            self.assertEqual(env.runner.calls[calls_before:], [index])
            return 1

        raise AssertionError(f"Unknown fault type: {fault}")

    def test_fault_injected_run_matches_reference_bar_for_bar(self):
        extra_risk_events = 0
        for index in range(BAR_COUNT):
            self.reference.add_candle(index)
            self.faulty.add_candle(index)
            fault = self.FAULTS.get(index)

            self.assertEqual(self.reference.process(index), 1)
            if fault is None:
                self.assertEqual(self.faulty.process(index), 1)
            else:
                extra_risk_events += self.apply_fault(index, fault)

            with self.subTest(bar=index, fault=fault):
                self.assertEqual(
                    env_signature(self.faulty), env_signature(self.reference)
                )
                reference_counts = journal_event_counts(self.reference.workspace)
                faulty_counts = journal_event_counts(self.faulty.workspace)
                extra = faulty_counts.pop("risk.decision", 0) - reference_counts.pop(
                    "risk.decision", 0
                )
                # Only a rolled-back order transaction may leave an extra
                # placement risk decision (and its journal event) behind.
                self.assertEqual(extra, extra_risk_events)
                self.assertEqual(faulty_counts, reference_counts)
                orders_so_far = PaperOrder.objects.filter(
                    account__in=[self.reference.account, self.faulty.account]
                ).count() // 2
                self.assertEqual(
                    PaperRiskDecision.objects.filter(
                        account=self.faulty.account, order__isnull=True
                    ).count(),
                    orders_so_far + extra_risk_events,
                )
                self.assertEqual(
                    PaperRiskDecision.objects.filter(
                        account=self.reference.account, order__isnull=True
                    ).count(),
                    orders_so_far,
                )
                for env in (self.reference, self.faulty):
                    link = env.refresh_link()
                    self.assertEqual(link.last_candle_at, env.timestamps[index])
                    self.assertIsNone(link.processing_candle_at)
                    self.assertIsNone(link.processing_started_at)
                    self.assertEqual(link.retry_count, 0)
                    self.assertEqual(link.last_error, "")
                    self.assertFalse(link.auto_paused)
                    self.assertFalse(link.account.auto_paused)
                    self.assertFalse(link.account.trading_paused)

        # The two environments ended in the same business state.
        self.assertEqual(env_signature(self.faulty), env_signature(self.reference))

        for env in (self.reference, self.faulty):
            account = env.refresh_account()
            link = env.refresh_link()
            self.assertEqual(link.last_candle_at, env.timestamps[-1])
            self.assertEqual(link.last_signal, SIGNALS[-1])
            self.assertFalse(
                Alert.objects.filter(
                    workspace=env.workspace,
                    source_type="paper_strategy_link",
                    is_resolved=False,
                ).exists()
            )
            orders = list(
                PaperOrder.objects.filter(account=account).prefetch_related("fills")
            )
            self.assertEqual(len(orders), 30)
            # Every bar runs the strategy once; retries rerun the bar for the
            # sandbox, signal-journal, place_order and fill-journal faults,
            # while the finish_link shortcut does not (36 + 8 calls).
            expected_calls = 36 if env is self.reference else 36 + 8
            self.assertEqual(len(env.runner.calls), expected_calls)
            for order in orders:
                self.assertEqual(order.status, PaperOrder.Status.FILLED)
                self.assertEqual(len(order.fills.all()), 1)
                chain = load_events(
                    account=account, correlation_id=order.correlation_id
                )
                types = [event.event_type for event in chain]
                self.assertEqual(types[0], "strategy.signal")
                for expected in ORDER_CHAIN_EVENTS:
                    self.assertIn(expected, types)
                for event in chain:
                    if event.aggregate_type == "paper_order":
                        self.assertEqual(event.aggregate_id, str(order.id))
            self.assertEqual(
                PaperLedgerEntry.objects.filter(account=account).count(), 31
            )

            report = evaluate_paper_reconciliation(workspace=env.workspace)
            self.assertTrue(report["ok"], report["accounts"])
            self.assertEqual(report["checked"], 1)
            self.assertEqual(report["clean"], 1)
            self.assertEqual(report["with_issues"], 0)
            self.assertEqual(report["resumed"], 0)

            reconciliation = reconcile_paper_account(account)
            self.assertTrue(reconciliation["ok"], reconciliation["issues"])
            comparison = compare_journal_to_database(account=account)
            self.assertTrue(comparison["ok"], comparison["issues"])
            self.assertEqual(comparison["orders_checked"], 30)
            self.assertEqual(comparison["accounts_checked"], 1)

            first = replay_journal(account=account)
            second = replay_journal(account=account)
            self.assertEqual(first.digest, second.digest)
            self.assertEqual(first.digest, comparison["digest"])
            self.assertEqual(first.anomalies, [])
            self.assertEqual(len(first.order_states), 30)
            state = first.account_states[str(account.id)]
            self.assertEqual(state["cash"], account.cash)
            self.assertEqual(state["ledger_entries"], 31)
            self.assertEqual(state["order_count"], 30)
            self.assertEqual(state["fill_count"], 30)


class ScheduledPartialFailureRetryTests(TestCase):
    """A scheduled job that fails halfway retries only the unfinished work."""

    JOB = "apps.paper_trading.tasks.catch_up_paper_strategy_links"

    def setUp(self):
        self.env_a = PaperEnvironment(label="sched-a", symbol="SCDAUSDT")
        self.env_b = PaperEnvironment(label="sched-b", symbol="SCDBUSDT")
        self.env_a.add_candle(0)
        self.env_b.add_candle(0)
        self.bar = START

    def test_partial_scheduled_failure_backs_off_and_finishes_without_duplicates(self):
        raw = catch_up_paper_strategy_links.run.__wrapped__
        original_place_order = paper_services.place_order
        place_calls = []
        runner = ScriptedRunner(SIGNALS)

        def flaky_place_order(*args, **kwargs):
            place_calls.append(kwargs["account"].pk)
            if len(place_calls) == 2:
                raise RuntimeError("injected worker crash after the first account")
            return original_place_order(*args, **kwargs)

        started = timezone.now()
        with patch.object(
            paper_services, "get_runner", return_value=runner
        ), patch.object(paper_services, "place_order", side_effect=flaky_place_order):
            with self.assertRaises(RuntimeError):
                run_scheduled_job(self.JOB, raw, now=started)

            first = ScheduledJobRun.objects.get(name=self.JOB)
            self.assertEqual(first.status, FAILED)
            self.assertEqual(first.attempt, 1)
            self.assertIsNotNone(first.next_retry_at)
            self.assertGreater(first.next_retry_at, first.finished_at)

            # One account completed its order and link; the other claimed the
            # bar and crashed before placing its order.
            completed = [
                env
                for env in (self.env_a, self.env_b)
                if PaperOrder.objects.filter(account=env.account).exists()
            ]
            self.assertEqual(len(completed), 1)
            done = completed[0]
            pending = self.env_b if done is self.env_a else self.env_a
            self.assertEqual(
                PaperOrder.objects.filter(account=done.account).count(), 1
            )
            pending_link = PaperStrategyLink.objects.get(pk=pending.link.pk)
            self.assertEqual(pending_link.processing_candle_at, self.bar)
            self.assertIsNone(pending_link.last_candle_at)
            self.assertEqual(
                PaperOrder.objects.filter(account=pending.account).count(), 0
            )

            # A rerun before the backoff has elapsed is skipped entirely.
            skipped = run_scheduled_job(
                self.JOB, raw, now=first.next_retry_at - timedelta(seconds=1)
            )
            self.assertIsNone(skipped)
            self.assertEqual(ScheduledJobRun.objects.filter(name=self.JOB).count(), 1)
            self.assertEqual(
                PaperOrder.objects.filter(account=done.account).count(), 1
            )
            self.assertEqual(runner.calls, [0, 0])

            # After the backoff the retry abandons the stale claim, leaves the
            # finished account alone and completes only the pending account.
            with patch.object(paper_services, "PROCESSING_STALE_AFTER", timedelta(0)):
                result = run_scheduled_job(
                    self.JOB, raw, now=first.next_retry_at + timedelta(seconds=1)
                )
            self.assertEqual(result, 1)
            self.assertEqual(runner.calls, [0, 0, 0])

        runs = list(ScheduledJobRun.objects.filter(name=self.JOB).order_by("attempt"))
        self.assertEqual([run.status for run in runs], [FAILED, SUCCEEDED])
        self.assertEqual([run.attempt for run in runs], [1, 2])
        self.assertEqual(runs[1].result, {"value": 1})
        self.assertIsNone(runs[1].next_retry_at)

        for env in (self.env_a, self.env_b):
            self.assertEqual(PaperOrder.objects.filter(account=env.account).count(), 1)
            link = env.refresh_link()
            self.assertEqual(link.last_candle_at, self.bar)
            self.assertEqual(link.last_signal, SIGNALS[0])
            self.assertIsNone(link.processing_candle_at)
            self.assertIsNone(link.processing_started_at)
            self.assertEqual(link.retry_count, 0)
            self.assertEqual(link.last_error, "")
            account = env.refresh_account()
            reconciliation = reconcile_paper_account(account)
            self.assertTrue(reconciliation["ok"], reconciliation["issues"])
            comparison = compare_journal_to_database(account=account)
            self.assertTrue(comparison["ok"], comparison["issues"])
            replay = replay_journal(account=account)
            self.assertEqual(replay.anomalies, [])
            self.assertEqual(replay.account_states[str(account.id)]["cash"], account.cash)