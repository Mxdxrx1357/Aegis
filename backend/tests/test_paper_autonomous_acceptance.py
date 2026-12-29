"""End-to-end acceptance suite for autonomous paper operation (P1-D).

The autonomous loop is driven the way Celery Beat drives it in production:
each scheduled paper job is called through its task entry point (so every
run goes through the scheduled-job ledger) while market data arrives bar by
bar. After each stage the read-only ``paper_operations_status`` snapshot
proves the workspace is ``ok`` when healthy, ``halted`` or ``degraded`` with
the right coded issue when something is wrong, and ``ok`` again once the
condition clears.

Scenarios:

1. A full multi-bar loop stays healthy through all nine scheduled paper jobs,
   including a resting limit order filled by the pending-order sweep.
2. A worker dies mid-catch-up with an expired job lease and a stale bar
   claim; status shows the interruption, maintenance reaps the lease, the
   restarted worker recovers and nothing is duplicated.
3. A tampered cash balance halts the account on reconciliation, blocks its
   link, and repair resumes it and skips the halted window.
4. A stalled catch-up worker makes links lag, then auto-pause; an operator
   resume and the next healthy cycle restore the workspace to ``ok``.
5. The workspace kill switch pauses all automatic links, the paused window
   is skipped, and resuming restores healthy operation.
"""

from datetime import timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.db.models import F
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading import tasks as paper_tasks
from apps.paper_trading.integrity import RECONCILIATION_PAUSE_PREFIX
from apps.paper_trading.models import (
    PaperAccount,
    PaperEquitySnapshot,
    PaperFill,
    PaperOrder,
)
from apps.paper_trading.operations_status import PAPER_JOBS, paper_operations_status
from apps.paper_trading.services import (
    PROCESSING_STALE_AFTER,
    account_snapshot,
    create_account,
    create_strategy_link,
    place_order,
    reconcile_paper_account,
    set_auto_trading_paused,
    update_strategy_link,
)
from apps.strategies.runner import StrategyRunResult
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.jobs import maintain_scheduled_jobs
from apps.workspaces.models import AuditLog, ScheduledJobRun
from apps.workspaces.services import create_workspace

TIMEFRAME = "1m"
CATCH_UP_JOB = "apps.paper_trading.tasks.catch_up_paper_strategy_links"
PENDING_JOB = "apps.paper_trading.tasks.process_paper_pending_orders"
LAG_JOB = "apps.paper_trading.tasks.evaluate_paper_link_lag"
RECONCILE_JOB = "apps.paper_trading.tasks.reconcile_paper_accounts"
ANOMALY_JOB = "apps.paper_trading.tasks.evaluate_paper_execution_anomalies"
RUNNING = ScheduledJobRun.Status.RUNNING
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED
ABANDONED = ScheduledJobRun.Status.ABANDONED

TASK_FUNCTIONS = {
    "apps.paper_trading.tasks.catch_up_paper_strategy_links": paper_tasks.catch_up_paper_strategy_links,
    "apps.paper_trading.tasks.process_paper_pending_orders": paper_tasks.process_paper_pending_orders,
    "apps.paper_trading.tasks.evaluate_paper_safety_pauses": paper_tasks.evaluate_paper_safety_pauses,
    "apps.paper_trading.tasks.reconcile_paper_accounts": paper_tasks.reconcile_paper_accounts,
    "apps.paper_trading.tasks.evaluate_paper_link_lag": paper_tasks.evaluate_paper_link_lag,
    "apps.paper_trading.tasks.evaluate_paper_drift": paper_tasks.evaluate_paper_drift,
    "apps.paper_trading.tasks.evaluate_paper_risk_alerts": paper_tasks.evaluate_paper_risk_alerts,
    "apps.paper_trading.tasks.evaluate_paper_execution_anomalies": paper_tasks.evaluate_paper_execution_anomalies,
    "apps.paper_trading.tasks.record_paper_equity_snapshots": paper_tasks.record_paper_equity_snapshots,
}
assert set(TASK_FUNCTIONS) == set(PAPER_JOBS)


class MomentumRunner:
    """Strategy runner: long when the latest close rose, otherwise flat."""

    def __init__(self):
        self.calls = 0

    def run(self, request):
        self.calls += 1
        signal = (
            1
            if len(request.prices) >= 2 and request.prices[-1] > request.prices[-2]
            else 0
        )
        return StrategyRunResult(signals=[signal] * len(request.prices))


@override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)
class AutonomousPaperAcceptanceTests(TestCase):
    def setUp(self):
        self.moment = timezone.now()
        minute = self.moment.astimezone(dt_timezone.utc).replace(
            second=0, microsecond=0
        )
        self.base = minute - timedelta(minutes=5)
        self.ts = [self.base + timedelta(minutes=index) for index in range(16)]

        self.user = User.objects.create_user(email="autonomous@example.com")
        self.workspace = create_workspace(name="Autonomous Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.alpha = create_account(
            workspace=self.workspace,
            name="Alpha",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        self.beta = create_account(
            workspace=self.workspace,
            name="Beta",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )
        self.alpha_link = self.make_link(self.alpha, "Momentum")
        self.beta_link = self.make_link(self.beta, "Breakout")
        self.runner = MomentumRunner()

    def make_link(self, account, strategy_name):
        strategy = create_strategy(workspace=self.workspace, name=strategy_name)
        version = add_strategy_version(
            strategy=strategy,
            code="def signal(prices):\n    return 0\n",
            created_by=self.user,
        )
        return create_strategy_link(
            account=account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            quantity=Decimal("2"),
            created_by=self.user,
        )

    def add_bar(self, index, close):
        price = Decimal(str(close))
        Candle.objects.create(
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            timestamp=self.ts[index],
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("10"),
        )

    def run_bars(self, closes, *, start=0):
        for offset, close in enumerate(closes):
            self.add_bar(start + offset, close)
            self.run_all_tasks()

    def run_task(self, name):
        with patch(
            "apps.paper_trading.services.get_runner", return_value=self.runner
        ):
            return TASK_FUNCTIONS[name]()

    def run_all_tasks(self):
        return {name: self.run_task(name) for name in PAPER_JOBS}

    def status(self, now=None):
        return paper_operations_status(self.workspace, now=now)

    def codes(self, result):
        return [issue["code"] for issue in result["issues"]]

    def refresh(self, account):
        account.refresh_from_db()
        return account

    def assert_ok(self, result):
        self.assertEqual(result["status"], "ok", result["issues"])
        self.assertEqual(result["issues"], [])

    def test_autonomous_loop_stays_ok_while_every_scheduled_job_runs(self):
        closes = [100, 101, 102, 103, 99, 98]
        for index, close in enumerate(closes):
            self.add_bar(index, close)
            if index == 3:
                resting = place_order(
                    account=self.refresh(self.alpha),
                    instrument=self.instrument,
                    side=PaperOrder.Side.BUY,
                    quantity=Decimal("1"),
                    order_type=PaperOrder.OrderType.LIMIT,
                    limit_price=Decimal("100"),
                    client_order_id="autonomous-resting-1",
                    created_by=self.user,
                )
                self.assertEqual(resting.status, PaperOrder.Status.PENDING)
            results = self.run_all_tasks()
            if index == 0:
                # Warm-up bar: both links claim it, no price change yet.
                self.assertEqual(results[CATCH_UP_JOB], 2)
                self.assertEqual(PaperOrder.objects.count(), 0)
            if index == 3:
                # The resting buy limit at 100 does not cross at 103.
                self.assertEqual(results[PENDING_JOB], 0)
                resting.refresh_from_db()
                self.assertEqual(resting.status, PaperOrder.Status.PENDING)
                pending = self.status()
                self.assert_ok(pending)
                self.assertEqual(pending["summary"]["open_orders"], 1)
            if index == 4:
                # The falling bar triggers strategy sells and fills the limit.
                self.assertEqual(results[CATCH_UP_JOB], 2)
                self.assertEqual(results[PENDING_JOB], 1)
                resting.refresh_from_db()
                self.assertEqual(resting.status, PaperOrder.Status.FILLED)
                positions = account_snapshot(self.refresh(self.alpha))["positions"]
                self.assertEqual(len(positions), 1)
                self.assertEqual(positions[0]["quantity"], Decimal("1"))
                self.assertEqual(positions[0]["average_cost"], Decimal("100"))
                filled = self.status()
                self.assert_ok(filled)
                self.assertEqual(filled["summary"]["open_orders"], 0)
            self.assertEqual(results[ANOMALY_JOB], 0)
            self.assert_ok(self.status())

        # Every scheduled paper job ran through the ledger and succeeded.
        final = self.status()
        self.assertIsNotNone(final["generated_at"])
        self.assertEqual(final["workspace_id"], str(self.workspace.id))
        self.assertFalse(final["auto_trading_paused"])
        self.assertEqual(
            final["summary"]["accounts"],
            {
                "total": 2,
                "active": 2,
                "paused": 0,
                "auto_paused": 0,
                "manually_paused": 0,
                "reconciliation_paused": 0,
            },
        )
        self.assertEqual(
            final["summary"]["links"],
            {"total": 2, "active": 2, "auto_paused": 0, "with_errors": 0, "lagging": 0},
        )
        self.assertEqual(final["summary"]["open_orders"], 0)
        self.assertEqual(
            final["summary"]["alerts"],
            {"open": 0, "critical": 0, "warning": 0, "info": 0},
        )
        self.assertEqual(
            final["summary"]["jobs"],
            {"tracked": 9, "overdue": 0, "dead_letter": 0, "stale": 0},
        )
        self.assertEqual(
            [row["name"] for row in final["jobs"]["tracked"]], list(PAPER_JOBS)
        )
        for row in final["jobs"]["tracked"]:
            self.assertEqual(row["status"], SUCCEEDED)
            self.assertFalse(row["overdue"])
            self.assertFalse(row["stale"])
            self.assertEqual(row["error"], "")
        self.assertEqual(final["reconciliation"]["job"]["name"], RECONCILE_JOB)
        self.assertEqual(final["reconciliation"]["job"]["status"], SUCCEEDED)
        self.assertIsNotNone(final["reconciliation"]["last_success_at"])
        self.assertEqual(final["reconciliation"]["paused_accounts"], [])
        self.assertEqual(final["alerts"], [])
        for row in final["links"]:
            self.assertTrue(row["is_active"])
            self.assertFalse(row["auto_paused"])
            self.assertEqual(row["last_candle_at"], self.ts[5].isoformat())
            self.assertIsNone(row["processing_candle_at"])
            self.assertEqual(row["last_error"], "")

        # The resting limit order was filled by the pending-order sweep at
        # its limit price, then closed by the strategy's next flat signal.
        resting.refresh_from_db()
        self.assertEqual(resting.status, PaperOrder.Status.FILLED)
        resting_fills = PaperFill.objects.filter(order=resting)
        self.assertEqual(resting_fills.count(), 1)
        self.assertEqual(resting_fills.get().price, Decimal("100"))
        for account in (self.alpha, self.beta):
            self.assertEqual(
                account_snapshot(self.refresh(account))["positions"], []
            )

        # Alpha: buy 2, sell 2, resting buy 1, sell 1. Beta: buy 2, sell 2.
        alpha_fills = PaperFill.objects.filter(order__account=self.alpha)
        beta_fills = PaperFill.objects.filter(order__account=self.beta)
        self.assertEqual(PaperOrder.objects.filter(account=self.alpha).count(), 4)
        self.assertEqual(PaperOrder.objects.filter(account=self.beta).count(), 2)
        self.assertEqual(
            list(alpha_fills.order_by("filled_at", "id").values_list("quantity", flat=True)),
            [Decimal("2"), Decimal("2"), Decimal("1.000000000000"), Decimal("1.000000000000")],
        )
        self.assertEqual(beta_fills.count(), 2)
        for account in (self.alpha, self.beta):
            self.assertTrue(reconcile_paper_account(self.refresh(account))["ok"])
        self.assertEqual(PaperEquitySnapshot.objects.count(), 2)

    def test_worker_restart_mid_catch_up_recovers_without_duplicate_orders(self):
        for index, close in enumerate([100, 101, 102]):
            self.add_bar(index, close)
            self.assertEqual(self.run_task(CATCH_UP_JOB), 2)
        self.assert_ok(self.status())

        # Bar 3 arrives. A worker claims it for Alpha and dies before finishing;
        # its job lease is never renewed.
        self.add_bar(3, 99)
        now = timezone.now()
        self.alpha_link.last_candle_at = self.ts[2]
        self.alpha_link.processing_candle_at = self.ts[3]
        self.alpha_link.processing_started_at = (
            now - PROCESSING_STALE_AFTER - timedelta(minutes=1)
        )
        self.alpha_link.save(
            update_fields=[
                "last_candle_at",
                "processing_candle_at",
                "processing_started_at",
            ]
        )
        crashed = ScheduledJobRun.objects.create(
            name=CATCH_UP_JOB,
            status=RUNNING,
            attempt=1,
            worker="autonomous-worker-1",
            started_at=now,
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=60),
        )

        # Five minutes later, before maintenance runs, the operator snapshot
        # shows the interruption: overdue and stale job plus a stale bar claim.
        future = now + timedelta(minutes=5)
        interrupted = self.status(now=future)
        self.assertEqual(interrupted["status"], "halted")
        codes = self.codes(interrupted)
        self.assertIn("job_overdue", codes)
        self.assertIn("job_stale", codes)
        self.assertIn("link_processing_stale", codes)
        self.assertNotIn("job_dead_letter", codes)
        self.assertEqual(interrupted["jobs"]["overdue"], [CATCH_UP_JOB])
        self.assertEqual(interrupted["jobs"]["stale"], [CATCH_UP_JOB])
        self.assertEqual(interrupted["jobs"]["dead_letter"], [])
        overdue_row = next(
            row for row in interrupted["jobs"]["tracked"] if row["name"] == CATCH_UP_JOB
        )
        self.assertEqual(overdue_row["status"], RUNNING)
        self.assertTrue(overdue_row["overdue"])
        self.assertEqual(overdue_row["threshold_seconds"], 180)
        self.assertEqual(overdue_row["overdue_for_seconds"], 300)
        alpha_row = next(
            row for row in interrupted["links"] if row["account_name"] == "Alpha"
        )
        self.assertTrue(alpha_row["stale_claim"])
        self.assertEqual(alpha_row["processing_candle_at"], self.ts[3].isoformat())
        beta_row = next(
            row for row in interrupted["links"] if row["account_name"] == "Beta"
        )
        self.assertFalse(beta_row["stale_claim"])

        # Maintenance reaps the dead lease. The job is no longer overdue or
        # stale, but Alpha's bar claim stays stale until catch-up runs again.
        report = maintain_scheduled_jobs(now=future)
        self.assertEqual(report["recovered"], 1)
        crashed.refresh_from_db()
        self.assertEqual(crashed.status, ABANDONED)
        self.assertEqual(crashed.finished_at, future)
        self.assertEqual(crashed.error, "Lease expired before the job finished.")
        reaped = self.status(now=future)
        self.assertEqual(reaped["status"], "degraded")
        self.assertEqual(self.codes(reaped), ["link_processing_stale"])
        self.assertEqual(reaped["jobs"]["overdue"], [])
        self.assertEqual(reaped["jobs"]["stale"], [])

        # The restarted worker records attempt 2, reclaims the stale bar claim
        # and processes bar 3 for both links exactly once.
        processed = self.run_task(CATCH_UP_JOB)
        self.assertEqual(processed, 2)
        crashed.refresh_from_db()
        self.assertEqual(crashed.status, ABANDONED)
        restarted = (
            ScheduledJobRun.objects.filter(name=CATCH_UP_JOB)
            .exclude(pk=crashed.pk)
            .order_by("-started_at", "-created_at")
            .first()
        )
        self.assertEqual(restarted.status, SUCCEEDED)
        self.assertEqual(restarted.attempt, 2)
        self.assertEqual(restarted.result, {"value": 2})

        for link in (self.alpha_link, self.beta_link):
            link.refresh_from_db()
            self.assertEqual(link.last_candle_at, self.ts[3])
            self.assertIsNone(link.processing_candle_at)
            self.assertIsNone(link.processing_started_at)
            self.assertEqual(link.last_error, "")
        self.assertEqual(
            PaperOrder.objects.filter(source_candle_at=self.ts[3]).count(), 2
        )
        for link in (self.alpha_link, self.beta_link):
            orders = PaperOrder.objects.filter(
                source_link=link, source_candle_at=self.ts[3]
            )
            self.assertEqual(orders.count(), 1)
            order = orders.get()
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            self.assertEqual(order.side, PaperOrder.Side.SELL)
            self.assertEqual(order.quantity, Decimal("2"))
            self.assertEqual(
                PaperFill.objects.filter(
                    order__source_link=link, order__source_candle_at=self.ts[3]
                ).count(),
                1,
            )

        # The rest of the tick's jobs run normally and the workspace is ok.
        self.run_all_tasks()
        final = self.status()
        self.assert_ok(final)
        self.assertEqual(final["jobs"]["overdue"], [])
        self.assertEqual(final["jobs"]["stale"], [])
        self.assertEqual(final["jobs"]["dead_letter"], [])
        self.assertEqual(final["reconciliation"]["paused_accounts"], [])
        for row in final["jobs"]["tracked"]:
            self.assertEqual(row["status"], SUCCEEDED)

        # Re-running catch-up after recovery adds nothing.
        order_count = PaperOrder.objects.count()
        fill_count = PaperFill.objects.count()
        self.assertEqual(self.run_task(CATCH_UP_JOB), 0)
        self.assertEqual(PaperOrder.objects.count(), order_count)
        self.assertEqual(PaperFill.objects.count(), fill_count)
        for account in (self.alpha, self.beta):
            self.assertEqual(account_snapshot(self.refresh(account))["positions"], [])
            self.assertTrue(reconcile_paper_account(self.refresh(account))["ok"])

    def test_reconciliation_halt_blocks_trading_until_repaired(self):
        self.run_bars([100, 101, 102, 103])
        self.assert_ok(self.status())

        # Tamper with stored cash so Alpha no longer reconciles. The
        # reconciliation job runs on its tick before the next catch-up.
        PaperAccount.objects.filter(pk=self.alpha.pk).update(
            cash=F("cash") - Decimal("100")
        )
        self.add_bar(4, 95)
        report = self.run_task(RECONCILE_JOB)
        self.assertFalse(report["ok"])
        self.assertEqual(report["paused"], 1)
        self.assertEqual(report["resumed"], 0)
        actions = {row["name"]: row for row in report["accounts"]}
        self.assertEqual(actions["Alpha"]["action"], "paused")
        self.assertIn("cash_mismatch", actions["Alpha"]["issues"])
        self.assertEqual(actions["Beta"]["action"], "clean")

        # In the same tick Alpha's link is skipped while Beta trades bar 4.
        self.assertEqual(self.run_task(CATCH_UP_JOB), 1)
        self.alpha_link.refresh_from_db()
        self.beta_link.refresh_from_db()
        self.assertEqual(self.alpha_link.last_candle_at, self.ts[3])
        self.assertEqual(self.beta_link.last_candle_at, self.ts[4])
        self.assertFalse(
            PaperOrder.objects.filter(
                account=self.alpha, source_candle_at=self.ts[4]
            ).exists()
        )
        beta_sell = PaperOrder.objects.get(
            account=self.beta, source_candle_at=self.ts[4]
        )
        self.assertEqual(beta_sell.side, PaperOrder.Side.SELL)
        self.assertEqual(beta_sell.quantity, Decimal("2"))
        self.assertEqual(beta_sell.status, PaperOrder.Status.FILLED)
        self.run_all_tasks()

        halted = self.status()
        self.assertEqual(halted["status"], "halted")
        codes = self.codes(halted)
        self.assertIn("account_reconciliation_paused", codes)
        self.assertIn("open_critical_alerts", codes)
        self.assertEqual(halted["issues"][0]["severity"], "critical")
        alpha_row = next(
            row for row in halted["accounts"] if row["name"] == "Alpha"
        )
        self.assertTrue(alpha_row["paused"])
        self.assertEqual(alpha_row["pause_kind"], "reconciliation")
        self.assertTrue(
            alpha_row["pause_reason"].startswith(RECONCILIATION_PAUSE_PREFIX)
        )
        self.assertEqual(halted["summary"]["accounts"]["reconciliation_paused"], 1)
        self.assertEqual(
            halted["reconciliation"]["paused_accounts"],
            [
                {
                    "account_id": str(self.alpha.id),
                    "name": "Alpha",
                    "reason": alpha_row["pause_reason"],
                }
            ],
        )
        self.assertEqual(halted["reconciliation"]["job"]["status"], SUCCEEDED)
        self.assertIsNotNone(halted["reconciliation"]["last_success_at"])
        self.assertTrue(
            AuditLog.objects.filter(action="paper_account.auto_paused").exists()
        )

        # A further bar arrives while Alpha is halted: only Beta trades it.
        self.add_bar(5, 96)
        self.assertEqual(self.run_task(CATCH_UP_JOB), 1)
        self.alpha_link.refresh_from_db()
        self.beta_link.refresh_from_db()
        self.assertEqual(self.alpha_link.last_candle_at, self.ts[3])
        self.assertEqual(self.beta_link.last_candle_at, self.ts[5])
        self.assertFalse(
            PaperOrder.objects.filter(
                account=self.alpha,
                source_candle_at__in=[self.ts[4], self.ts[5]],
            ).exists()
        )
        beta_buy = PaperOrder.objects.get(
            account=self.beta, source_candle_at=self.ts[5]
        )
        self.assertEqual(beta_buy.side, PaperOrder.Side.BUY)
        self.assertEqual(beta_buy.quantity, Decimal("2"))
        self.assertEqual(beta_buy.status, PaperOrder.Status.FILLED)
        still_halted = self.status()
        self.assertEqual(still_halted["status"], "halted")
        self.assertIn("account_reconciliation_paused", self.codes(still_halted))

        # Repair the tampered cash. The reconciliation job resumes Alpha,
        # resolves the alert and the workspace returns to ok.
        PaperAccount.objects.filter(pk=self.alpha.pk).update(
            cash=F("cash") + Decimal("100")
        )
        self.run_all_tasks()
        repaired = self.status()
        self.assert_ok(repaired)
        alpha = self.refresh(self.alpha)
        self.assertFalse(alpha.auto_paused)
        self.assertFalse(alpha.trading_paused)
        self.assertEqual(alpha.auto_pause_reason, "")
        self.assertIsNone(alpha.auto_paused_at)
        self.assertEqual(repaired["summary"]["alerts"]["open"], 0)
        self.assertEqual(repaired["reconciliation"]["paused_accounts"], [])
        self.assertTrue(
            AuditLog.objects.filter(
                action="paper_account.auto_resumed", target_id=str(self.alpha.id)
            ).exists()
        )
        # Resuming moves the link to the newest stored candle so the halted
        # window (bars 4 and 5) is not traded.
        self.alpha_link.refresh_from_db()
        self.assertEqual(self.alpha_link.last_candle_at, self.ts[5])

        # Alpha kept its position through the halt (bars 4 and 5 were not
        # traded). Trading resumes on the next bar after the halt: the falling
        # close closes the held position.
        self.add_bar(6, 90)
        self.run_all_tasks()
        alpha_orders = PaperOrder.objects.filter(account=self.alpha)
        self.assertFalse(
            alpha_orders.filter(
                source_candle_at__in=[self.ts[4], self.ts[5]]
            ).exists()
        )
        resumed_order = alpha_orders.get(source_candle_at=self.ts[6])
        self.assertEqual(resumed_order.side, PaperOrder.Side.SELL)
        self.assertEqual(resumed_order.quantity, Decimal("2"))
        self.assertEqual(resumed_order.status, PaperOrder.Status.FILLED)
        self.assertEqual(account_snapshot(self.refresh(self.alpha))["positions"], [])
        # Beta, never halted, closes its bar-5 position on the same bar.
        beta_order = PaperOrder.objects.get(
            account=self.beta, source_candle_at=self.ts[6]
        )
        self.assertEqual(beta_order.side, PaperOrder.Side.SELL)
        self.assertEqual(beta_order.status, PaperOrder.Status.FILLED)
        self.assertEqual(account_snapshot(self.refresh(self.beta))["positions"], [])
        self.assert_ok(self.status())
        for account in (self.alpha, self.beta):
            self.assertTrue(reconcile_paper_account(self.refresh(account))["ok"])

    def test_stalled_catch_up_degrades_then_operator_resume_recovers(self):
        self.run_bars([100, 101, 102])
        self.assert_ok(self.status())

        # Five bars arrive while the catch-up worker is not processing them.
        for index, close in enumerate([103, 104, 105, 106, 107], start=3):
            self.add_bar(index, close)

        # First lag check: warning alerts and lag counters, still degraded.
        self.assertEqual(self.run_task(LAG_JOB), 2)
        first = self.status()
        self.assertEqual(first["status"], "degraded")
        self.assertIn("link_lagging", self.codes(first))
        self.assertIn("open_warning_alerts", self.codes(first))
        self.assertEqual(first["summary"]["links"]["lagging"], 2)
        self.assertEqual(first["summary"]["alerts"]["warning"], 2)
        self.assertEqual([row["lag_count"] for row in first["links"]], [1, 1])
        self.assertNotIn("link_auto_paused", self.codes(first))

        # Second check escalates; the third auto-pauses both links.
        self.assertEqual(self.run_task(LAG_JOB), 2)
        self.assertEqual([row["lag_count"] for row in self.status()["links"]], [2, 2])
        self.assertEqual(self.run_task(LAG_JOB), 0)
        paused = self.status()
        self.assertEqual(paused["status"], "degraded")
        self.assertEqual(self.codes(paused), ["link_auto_paused", "link_auto_paused"])
        self.assertEqual(paused["summary"]["links"]["auto_paused"], 2)
        self.assertEqual(paused["summary"]["links"]["lagging"], 0)
        self.assertEqual(paused["summary"]["alerts"]["open"], 0)
        for row in paused["links"]:
            self.assertTrue(row["auto_paused"])
            self.assertEqual(row["auto_pause_reason"], "Auto-paused: worker lag.")
            self.assertEqual(row["lag_count"], 3)
            self.assertEqual(row["last_candle_at"], self.ts[2].isoformat())

        # An operator resumes both links; they restart from the newest bar.
        for link in (self.alpha_link, self.beta_link):
            update_strategy_link(link=link, is_active=True, actor=self.user)
        resumed = self.status()
        self.assertEqual(resumed["status"], "degraded")
        self.assertEqual(self.codes(resumed), ["link_lagging", "link_lagging"])
        for row in resumed["links"]:
            self.assertFalse(row["auto_paused"])
            self.assertEqual(row["auto_pause_reason"], "")
            self.assertEqual(row["last_candle_at"], self.ts[7].isoformat())
            self.assertEqual(row["lag_count"], 3)

        # The next healthy bar trades for both links and clears the lag flag.
        self.add_bar(8, 92)
        self.run_all_tasks()
        self.assert_ok(self.status())
        for link, account in (
            (self.alpha_link, self.alpha),
            (self.beta_link, self.beta),
        ):
            # The missed bars 3-7 are never traded; only bar 8 trades.
            self.assertFalse(
                PaperOrder.objects.filter(
                    source_link=link,
                    source_candle_at__gte=self.ts[3],
                    source_candle_at__lte=self.ts[7],
                ).exists()
            )
            orders = PaperOrder.objects.filter(
                source_link=link, source_candle_at=self.ts[8]
            )
            self.assertEqual(orders.count(), 1)
            order = orders.get()
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            self.assertEqual(order.side, PaperOrder.Side.SELL)
            self.assertEqual(order.quantity, Decimal("2"))
            self.assertEqual(account_snapshot(self.refresh(account))["positions"], [])
            self.assertTrue(reconcile_paper_account(self.refresh(account))["ok"])
            link.refresh_from_db()
            self.assertEqual(link.last_candle_at, self.ts[8])
            self.assertEqual(link.lag_count, 0)

    def test_workspace_kill_switch_pauses_loop_and_resume_skips_paused_window(self):
        self.run_bars([100, 101])
        self.assert_ok(self.status())
        for account in (self.alpha, self.beta):
            positions = account_snapshot(self.refresh(account))["positions"]
            self.assertEqual(len(positions), 1)
            self.assertEqual(positions[0]["quantity"], Decimal("2"))
            self.assertEqual(positions[0]["average_cost"], Decimal("101"))

        # Operator pulls the workspace kill switch.
        set_auto_trading_paused(
            workspace=self.workspace, paused=True, actor=self.user
        )
        paused = self.status()
        self.assertEqual(paused["status"], "degraded")
        self.assertTrue(paused["auto_trading_paused"])
        self.assertEqual(self.codes(paused), ["workspace_auto_trading_paused"])

        # A falling bar arrives while paused; no link processes it.
        self.add_bar(2, 99)
        self.assertEqual(self.run_task(CATCH_UP_JOB), 0)
        self.assertEqual(self.run_task(PENDING_JOB), 0)
        for link in (self.alpha_link, self.beta_link):
            link.refresh_from_db()
            self.assertEqual(link.last_candle_at, self.ts[1])
        self.assertEqual(
            PaperOrder.objects.filter(source_candle_at=self.ts[2]).count(), 0
        )
        self.assertEqual(self.status()["status"], "degraded")

        # Releasing the kill switch returns the workspace to ok and skips the
        # paused bar; the next bar after release trades normally.
        set_auto_trading_paused(
            workspace=self.workspace, paused=False, actor=self.user
        )
        resumed = self.status()
        self.assert_ok(resumed)
        self.assertFalse(resumed["auto_trading_paused"])
        for link in (self.alpha_link, self.beta_link):
            link.refresh_from_db()
            self.assertEqual(link.last_candle_at, self.ts[2])
        self.assertTrue(
            AuditLog.objects.filter(action="paper_trading.paused").exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(action="paper_trading.resumed").exists()
        )

        self.add_bar(3, 97)
        self.run_all_tasks()
        self.assert_ok(self.status())
        self.assertEqual(
            PaperOrder.objects.filter(source_candle_at=self.ts[2]).count(), 0
        )
        self.assertEqual(
            PaperOrder.objects.filter(source_candle_at=self.ts[3]).count(), 2
        )
        for link, account in (
            (self.alpha_link, self.alpha),
            (self.beta_link, self.beta),
        ):
            order = PaperOrder.objects.get(source_link=link, source_candle_at=self.ts[3])
            self.assertEqual(order.side, PaperOrder.Side.SELL)
            self.assertEqual(order.quantity, Decimal("2"))
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            self.assertEqual(account_snapshot(self.refresh(account))["positions"], [])
            self.assertTrue(reconcile_paper_account(self.refresh(account))["ok"])