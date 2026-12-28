"""End-to-end platform acceptance test (Phase 12).

One clean "deployment" (an empty test database) is driven through the central
workflow from the roadmap:

1. Start from a clean deployment (fresh database and workspace).
2. Connect a market-data adapter.
3. Ingest and validate candle data, rejecting malformed rows.
4. Run several independent strategies on separate accounts.
5. Evaluate risk policies, including a blocked order and a raised limit.
6. Generate simulated orders (strategy-driven market orders and a resting limit).
7. Process simulated executions (immediate fills, pending sweep, cancellation).
8. Update virtual accounts, equity snapshots and the workspace portfolio.
9. Monitor health, metrics, service heartbeats and scheduled-job health.
10. Interrupt a worker mid-bar and mid-job, then recover.
11. Verify no logical operation is duplicated on redelivery or re-run.
12. Reconstruct the activity from order events, the ledger, reconciliation and
    the audit hash chain.
"""

from datetime import timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.ingestion import CandleRecord, ingest_from_adapter
from apps.markets.models import Candle, Instrument
from apps.markets.quality import check_candle_quality
from apps.paper_trading.integrity import verify_paper_accounts
from apps.paper_trading.models import (
    PaperEquitySnapshot,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperRiskDecision,
)
from apps.paper_trading.services import (
    PROCESSING_STALE_AFTER,
    account_snapshot,
    cancel_order,
    catch_up_strategy_links,
    create_account,
    create_strategy_link,
    place_order,
    portfolio_snapshot,
    process_new_candles,
    process_pending_orders,
    reconcile_paper_account,
    record_all_equity_snapshots,
    update_account_risk_limits,
)
from apps.paper_trading.tasks import catch_up_paper_strategy_links
from apps.strategies.runner import StrategyRunResult
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.audit_chain import verify_audit_chain
from apps.workspaces.jobs import scheduled_job_health
from apps.workspaces.models import (
    Alert,
    AuditLog,
    ScheduledJobRun,
    ServiceHeartbeat,
)
from apps.workspaces.services import (
    create_workspace,
    record_service_heartbeat,
    service_health,
)
from apps.workspaces.tasks import record_celery_heartbeat

TIMEFRAME = "1m"
CATCH_UP_JOB = "apps.paper_trading.tasks.catch_up_paper_strategy_links"
ABANDONED = ScheduledJobRun.Status.ABANDONED
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED


class AcceptanceFeedAdapter:
    """In-memory market-data adapter publishing one provider label."""

    provider_name = "acceptance-feed"

    def __init__(self, records):
        self.records = list(records)

    def fetch_candles(self, *, instrument, timeframe, start, end):
        return list(self.records)


def candle_record(timestamp, close):
    close = Decimal(close)
    return CandleRecord(
        timestamp=timestamp,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=Decimal("10"),
    )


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


def order_event_types(order):
    return list(order.events.order_by("sequence").values_list("event_type", flat=True))


class PlatformAcceptanceTestCase(TestCase):
    """Shared clean-deployment setup for the acceptance scenarios."""

    def setUp(self):
        self.moment = timezone.now()
        minute = self.moment.astimezone(dt_timezone.utc).replace(
            second=0, microsecond=0
        )
        # Six one-minute bars ending with the current minute, so every bar is
        # fresh enough to pass the paper data-quality gate.
        self.base = minute - timedelta(minutes=5)
        self.timestamps = [self.base + timedelta(minutes=index) for index in range(6)]

        self.user = User.objects.create_user(email="acceptance@example.com")
        self.workspace = create_workspace(name="Acceptance Desk", owner=self.user)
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
            max_order_value=Decimal("50"),
            created_by=self.user,
        )
        self.alpha_link = self._create_link(self.alpha, "Momentum")
        self.beta_link = self._create_link(self.beta, "Breakout")
        self.runner = MomentumRunner()
        self.client = Client()

    def _create_link(self, account, strategy_name):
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

    def fresh(self, account):
        account.refresh_from_db()
        return account

    def ingest(self, closes, *, offset=0):
        records = [
            candle_record(self.timestamps[offset + index], close)
            for index, close in enumerate(closes)
        ]
        # One malformed row proves invalid adapter data is rejected, not stored.
        records.append(
            candle_record(self.timestamps[0] - timedelta(minutes=1), "-5")
        )
        return ingest_from_adapter(
            adapter=AcceptanceFeedAdapter(records),
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            start=self.timestamps[0] - timedelta(minutes=1),
            end=self.timestamps[offset + len(closes) - 1],
        )

    def run_links(self, timestamps, runner=None):
        return process_new_candles(
            instrument=self.instrument,
            timeframe=TIMEFRAME,
            timestamps=timestamps,
            runner=runner or self.runner,
        )

    def initial_round(self):
        """Stream five bars through a blocked signal, a fill and an exit."""
        # Bar 0: warm-up bar, no price change yet, so both links stay flat.
        self.assertEqual(self.ingest([100]).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[0:1]), 2)
        # Bar 1: rising close; Alpha buys at the bar close, Beta is blocked.
        self.assertEqual(self.ingest([101], offset=1).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[1:2]), 2)
        # Bar 2: still rising; Alpha holds, Beta is blocked by its limit again.
        self.assertEqual(self.ingest([102], offset=2).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[2:3]), 2)
        update_account_risk_limits(
            account=self.beta,
            limits={"max_order_value": Decimal("1000")},
            actor=self.user,
        )
        # Bar 3: Beta's signal now fills at the bar close; Alpha keeps holding.
        self.assertEqual(self.ingest([103], offset=3).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[3:4]), 2)
        # Bar 4: a falling close closes both positions at the bar close.
        self.assertEqual(self.ingest([99], offset=4).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[4:5]), 2)


@override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)
class PlatformAcceptanceTests(PlatformAcceptanceTestCase):
    def test_central_acceptance_workflow(self):
        # Steps 2-3: connect the adapter; ingest and validate the candles.
        result = self.ingest([100, 101])
        self.assertEqual(result.inserted, 2)
        self.assertEqual(result.updated, 0)
        self.assertEqual(result.accepted, 2)
        self.assertEqual(len(result.rejected), 1)
        self.assertEqual(result.rejected[0].index, 2)
        self.assertIn("greater than zero", result.rejected[0].reason)
        stored = Candle.objects.filter(instrument=self.instrument, timeframe=TIMEFRAME)
        self.assertEqual(stored.count(), 2)
        self.assertEqual(set(stored.values_list("source", flat=True)), {"acceptance-feed"})
        quality = check_candle_quality(self.instrument, TIMEFRAME)
        self.assertEqual(quality["status"], "ok")
        self.assertEqual(quality["candle_count"], 2)
        self.assertFalse(quality["stale"])

        # Warm-up bar: no price change, so both links stay flat.
        self.assertEqual(self.run_links(self.timestamps[0:1]), 2)
        self.assertEqual(PaperOrder.objects.count(), 0)

        # Steps 4-5: a rising bar signals long for both independent strategies.
        self.assertEqual(self.run_links(self.timestamps[1:2]), 2)
        self.alpha_link.refresh_from_db()
        self.beta_link.refresh_from_db()
        self.assertEqual(self.alpha_link.last_signal, 1)
        self.assertEqual(self.beta_link.last_signal, 1)
        self.assertIn("maximum order value", self.beta_link.last_error.lower())
        alpha_snapshot = account_snapshot(self.fresh(self.alpha))
        self.assertEqual(len(alpha_snapshot["positions"]), 1)
        self.assertEqual(alpha_snapshot["positions"][0]["quantity"], Decimal("2"))
        self.assertEqual(alpha_snapshot["positions"][0]["average_cost"], Decimal("101"))
        self.assertEqual(PaperFill.objects.filter(order__account=self.alpha).count(), 1)
        self.assertEqual(PaperOrder.objects.filter(account=self.beta).count(), 0)

        # Bar 2 keeps rising: Alpha holds, Beta's signal is blocked again.
        self.assertEqual(self.ingest([102], offset=2).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[2:3]), 2)
        self.alpha_link.refresh_from_db()
        self.beta_link.refresh_from_db()
        self.assertEqual(self.beta_link.last_candle_at, self.timestamps[2])
        self.assertEqual(self.alpha_link.last_candle_at, self.timestamps[2])
        blocked = list(
            PaperRiskDecision.objects.filter(
                account=self.beta,
                source_link=self.beta_link,
                stage=PaperRiskDecision.Stage.PLACEMENT,
            )
        )
        self.assertEqual(len(blocked), 2)
        for decision in blocked:
            self.assertEqual(decision.outcome, PaperRiskDecision.Outcome.BLOCKED)
            self.assertEqual(decision.reasons[0]["code"], "order_value")
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id=str(self.beta_link.pk),
        )
        self.assertEqual(alert.kind, Alert.Kind.RISK_LIMIT)
        self.assertFalse(alert.is_resolved)

        # Step 5: raise Beta's order-value limit; its next signal fills at 103.
        update_account_risk_limits(
            account=self.beta,
            limits={"max_order_value": Decimal("1000")},
            actor=self.user,
        )
        self.assertEqual(self.ingest([103], offset=3).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[3:4]), 2)
        self.beta_link.refresh_from_db()
        self.assertEqual(self.beta_link.last_error, "")
        self.assertTrue(
            PaperRiskDecision.objects.filter(
                account=self.beta,
                source_link=self.beta_link,
                stage=PaperRiskDecision.Stage.PLACEMENT,
                outcome=PaperRiskDecision.Outcome.ALLOWED,
            ).exists()
        )
        beta_snapshot = account_snapshot(self.fresh(self.beta))
        self.assertEqual(len(beta_snapshot["positions"]), 1)
        self.assertEqual(beta_snapshot["positions"][0]["quantity"], Decimal("2"))
        self.assertEqual(beta_snapshot["positions"][0]["market_price"], Decimal("103"))
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)
        # Orders placed by a strategy link are attributed to the link, not a user.
        self.assertIsNone(
            PaperOrder.objects.get(source_link=self.beta_link).created_by
        )

        # Steps 6-7: a falling bar closes both positions with simulated sells.
        self.assertEqual(self.ingest([99], offset=4).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[4:5]), 2)
        for account in (self.alpha, self.beta):
            snapshot = account_snapshot(self.fresh(account))
            self.assertEqual(snapshot["positions"], [])
            self.assertEqual(snapshot["positions_value"], Decimal("0"))
            self.assertEqual(snapshot["equity"], snapshot["cash"])
            self.assertTrue(reconcile_paper_account(self.fresh(account))["ok"])
        self.assertEqual(
            PaperFill.objects.filter(order__source_link=self.alpha_link).count(), 2
        )
        self.assertEqual(
            PaperFill.objects.filter(order__source_link=self.beta_link).count(), 2
        )

        # A resting limit order, an idempotent replay, the pending sweep and a cancel.
        resting = place_order(
            account=self.fresh(self.alpha),
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
            order_type=PaperOrder.OrderType.LIMIT,
            limit_price=Decimal("50"),
            client_order_id="acceptance-resting-1",
            created_by=self.user,
        )
        self.assertEqual(resting.status, PaperOrder.Status.PENDING)
        alpha_orders = PaperOrder.objects.filter(account=self.alpha).count()
        replay = place_order(
            account=self.fresh(self.alpha),
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
            order_type=PaperOrder.OrderType.LIMIT,
            limit_price=Decimal("50"),
            client_order_id="acceptance-resting-1",
            created_by=self.user,
        )
        self.assertEqual(replay.pk, resting.pk)
        self.assertTrue(replay.idempotent_replay)
        self.assertEqual(PaperOrder.objects.filter(account=self.alpha).count(), alpha_orders)
        self.assertEqual(process_pending_orders(account=self.fresh(self.alpha)), 0)
        resting.refresh_from_db()
        self.assertEqual(resting.status, PaperOrder.Status.PENDING)
        cancelled = cancel_order(
            account=self.fresh(self.alpha), order=resting, actor=self.user
        )
        self.assertEqual(cancelled.status, PaperOrder.Status.CANCELLED)

        # Step 8: equity snapshots and the workspace portfolio reflect the accounts.
        self.assertEqual(record_all_equity_snapshots(at=self.moment), 2)
        self.assertEqual(record_all_equity_snapshots(at=self.moment), 2)
        self.assertEqual(PaperEquitySnapshot.objects.count(), 2)
        day = self.moment.astimezone(dt_timezone.utc).date()
        for account in (self.alpha, self.beta):
            row = PaperEquitySnapshot.objects.get(account=account, recorded_for=day)
            snapshot = account_snapshot(self.fresh(account))
            self.assertEqual(row.cash, snapshot["cash"])
            self.assertEqual(row.equity, snapshot["equity"])
        portfolio = portfolio_snapshot(self.workspace)
        self.assertEqual(set(portfolio), {"limits", "exposure"})
        self.assertEqual(Decimal(portfolio["exposure"]["gross"]), Decimal("0"))
        self.assertEqual(Decimal(portfolio["exposure"]["net"]), Decimal("0"))

    def test_monitoring_endpoints_and_registered_jobs(self):
        # Step 9: health probe, Prometheus metrics, job ledger and service heartbeats.
        health = self.client.get("/healthz/")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok", "database": "ok"})
        metrics = self.client.get("/metrics/")
        self.assertEqual(metrics.status_code, 200)
        body = metrics.content.decode()
        for family in ("aegis_paper_orders", "aegis_alerts_open", "aegis_process_threads"):
            self.assertIn(family, body)

        self.assertEqual(record_celery_heartbeat(), "ok")
        record_service_heartbeat(
            ServiceHeartbeat.Service.REALTIME_STREAM,
            {"source": "acceptance"},
            now=self.moment,
        )
        heartbeat_name = "apps.workspaces.tasks.record_celery_heartbeat"
        job = ScheduledJobRun.objects.get(name=heartbeat_name)
        self.assertEqual(job.status, SUCCEEDED)
        jobs = {item["name"]: item for item in scheduled_job_health()}
        self.assertEqual(jobs[heartbeat_name]["status"], SUCCEEDED)
        self.assertFalse(jobs[heartbeat_name]["stale"])

        report = service_health(now=self.moment)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(
            {item["service"] for item in report["services"]},
            set(ServiceHeartbeat.Service.values),
        )
        self.assertTrue(all(item["status"] == "ok" for item in report["services"]))
        self.assertEqual(report["queue"]["status"], "ok")

    def test_worker_interruption_recovers_without_duplicate_orders(self):
        self.initial_round()
        self.assertEqual(self.ingest([105], offset=5).inserted, 1)
        bar = self.timestamps[5]

        # Step 10: a worker claimed bar 5 for Alpha and died before finishing,
        # and its catch-up job lease expired.
        self.alpha_link.last_candle_at = self.timestamps[4]
        self.alpha_link.processing_candle_at = bar
        self.alpha_link.processing_started_at = (
            timezone.now() - PROCESSING_STALE_AFTER - timedelta(minutes=1)
        )
        self.alpha_link.save(
            update_fields=[
                "last_candle_at",
                "processing_candle_at",
                "processing_started_at",
            ]
        )
        self.beta_link.refresh_from_db()
        self.assertEqual(self.beta_link.last_candle_at, self.timestamps[4])
        now = timezone.now()
        crashed = ScheduledJobRun.objects.create(
            name=CATCH_UP_JOB,
            status=ScheduledJobRun.Status.RUNNING,
            attempt=1,
            worker="acceptance-worker-1",
            started_at=now - timedelta(minutes=10),
            heartbeat_at=now - timedelta(minutes=9),
            lease_expires_at=now - timedelta(minutes=1),
        )

        # The next scheduled catch-up run abandons the expired lease, reclaims
        # the stale bar claim and processes bar 5 for both links exactly once.
        with patch(
            "apps.paper_trading.services.get_runner", return_value=self.runner
        ):
            processed = catch_up_paper_strategy_links()
        self.assertEqual(processed, 2)
        runs = list(ScheduledJobRun.objects.filter(name=CATCH_UP_JOB).order_by("attempt"))
        self.assertEqual([run.status for run in runs], [ABANDONED, SUCCEEDED])
        self.assertEqual(runs[0].pk, crashed.pk)
        self.assertEqual(runs[0].error, "Lease expired before the job finished.")
        self.assertEqual(runs[1].attempt, 2)
        self.assertEqual(runs[1].result, {"value": 2})
        jobs = {item["name"]: item for item in scheduled_job_health()}
        self.assertEqual(jobs[CATCH_UP_JOB]["status"], SUCCEEDED)
        self.assertEqual(jobs[CATCH_UP_JOB]["attempt"], 2)
        self.assertFalse(jobs[CATCH_UP_JOB]["stale"])

        self.alpha_link.refresh_from_db()
        self.beta_link.refresh_from_db()
        for link in (self.alpha_link, self.beta_link):
            self.assertEqual(link.last_candle_at, bar)
            self.assertIsNone(link.processing_candle_at)
            self.assertIsNone(link.processing_started_at)
            self.assertEqual(link.last_error, "")
        for account, link in (
            (self.alpha, self.alpha_link),
            (self.beta, self.beta_link),
        ):
            orders = PaperOrder.objects.filter(source_link=link, source_candle_at=bar)
            self.assertEqual(orders.count(), 1)
            order = orders.get()
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            self.assertEqual(order.side, PaperOrder.Side.BUY)
            self.assertEqual(order.quantity, Decimal("2"))
            snapshot = account_snapshot(self.fresh(account))
            self.assertEqual(len(snapshot["positions"]), 1)
            self.assertEqual(snapshot["positions"][0]["quantity"], Decimal("2"))
            self.assertEqual(PaperFill.objects.filter(order__source_link=link).count(), 3)
        portfolio = portfolio_snapshot(self.workspace)
        self.assertEqual(Decimal(portfolio["exposure"]["gross"]), Decimal("420"))

        # Step 11: redelivered candles, repeated processing and repeated catch-up
        # add nothing and leave exactly one order per link and bar.
        redelivered = self.ingest([100, 101, 102, 103, 99, 105])
        self.assertEqual(redelivered.inserted, 0)
        self.assertEqual(redelivered.updated, 6)
        self.assertEqual(redelivered.revised, 0)
        self.assertEqual(redelivered.rejected[0].index, 6)
        self.assertEqual(
            Candle.objects.filter(instrument=self.instrument, timeframe=TIMEFRAME).count(), 6
        )
        order_count = PaperOrder.objects.count()
        fill_count = PaperFill.objects.count()
        self.assertEqual(self.run_links(self.timestamps), 0)
        self.assertEqual(catch_up_strategy_links(runner=self.runner), 0)
        self.assertEqual(PaperOrder.objects.count(), order_count)
        self.assertEqual(PaperFill.objects.count(), fill_count)
        # Alpha: buy, sell, buy. Beta: buy, sell, buy.
        self.assertEqual(order_count, 6)

    def test_activity_reconstructs_from_persistent_records(self):
        # Steps 5-7: one full round plus a second entry and a cancelled limit order.
        self.initial_round()
        self.assertEqual(self.ingest([105], offset=5).inserted, 1)
        self.assertEqual(self.run_links(self.timestamps[5:6]), 2)
        resting = place_order(
            account=self.fresh(self.alpha),
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
            order_type=PaperOrder.OrderType.LIMIT,
            limit_price=Decimal("50"),
            client_order_id="acceptance-resting-1",
            created_by=self.user,
        )
        cancel_order(account=self.fresh(self.alpha), order=resting, actor=self.user)

        # Step 12: every order's lifecycle is reconstructed from its events.
        order = PaperOrder.objects.get(
            source_link=self.alpha_link, source_candle_at=self.timestamps[1]
        )
        self.assertEqual(
            order_event_types(order),
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        self.assertEqual(
            list(order.events.order_by("sequence").values_list("sequence", flat=True)),
            [1, 2, 3, 4, 5],
        )
        self.assertEqual(
            order_event_types(resting),
            ["created", "validated", "submitted", "acknowledged", "cancelled"],
        )

        # Fills and the append-only ledger explain the stored cash balance.
        fill = order.fills.get()
        self.assertEqual(fill.quantity, Decimal("2"))
        self.assertEqual(fill.price, Decimal("101"))
        self.assertEqual(fill.fee, Decimal("0.202"))
        alpha = self.fresh(self.alpha)
        entries = list(alpha.ledger_entries.order_by("sequence"))
        self.assertEqual(
            entries[0].entry_type, PaperLedgerEntry.EntryType.INITIAL_DEPOSIT
        )
        self.assertEqual(
            [entry.sequence for entry in entries], list(range(1, len(entries) + 1))
        )
        self.assertEqual(entries[-1].balance_after, alpha.cash)

        # Reconciliation, the workspace integrity sweep and the audit hash chain agree.
        report = reconcile_paper_account(alpha)
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["cash_difference"], Decimal("0"))
        self.assertEqual(report["order_count"], 4)
        self.assertEqual(report["fill_count"], 3)
        self.assertEqual(report["filled_orders"], 3)
        self.assertEqual(report["cancelled_orders"], 1)
        self.assertEqual(report["pending_orders"], 0)
        self.assertEqual(report["ledger_entry_count"], 4)

        integrity = verify_paper_accounts(workspace=self.workspace)
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["checked"], 2)
        self.assertEqual(integrity["clean"], 2)
        self.assertEqual(integrity["with_issues"], 0)

        chain = verify_audit_chain(workspace=self.workspace)
        self.assertTrue(chain["ok"])
        self.assertGreater(chain["entries"], 0)
        self.assertEqual(chain["issues"], [])
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.created"
            ).count(),
            2,
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.filled"
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.risk_limits_updated"
            ).exists()
        )

    def test_workflow_repeats_over_many_bars_without_state_drift(self):
        # Extend the clock window so two full up/down cycles fit before "now".
        minute = self.moment.astimezone(dt_timezone.utc).replace(
            second=0, microsecond=0
        )
        self.base = minute - timedelta(minutes=11)
        self.timestamps = [self.base + timedelta(minutes=index) for index in range(12)]
        closes = [100, 102, 101, 103, 100, 105, 100, 102, 101, 103, 100, 105]
        update_account_risk_limits(
            account=self.beta,
            limits={"max_order_value": Decimal("1000")},
            actor=self.user,
        )
        result = self.ingest(closes)
        self.assertEqual(result.inserted, 12)
        self.assertEqual(result.rejected[0].index, 12)
        self.assertEqual(self.run_links(self.timestamps), 24)

        for account, link in (
            (self.alpha, self.alpha_link),
            (self.beta, self.beta_link),
        ):
            self.assertEqual(PaperOrder.objects.filter(source_link=link).count(), 11)
            self.assertEqual(
                PaperFill.objects.filter(order__source_link=link).count(), 11
            )
            snapshot = account_snapshot(self.fresh(account))
            self.assertEqual(len(snapshot["positions"]), 1)
            self.assertEqual(snapshot["positions"][0]["quantity"], Decimal("2"))
            report = reconcile_paper_account(self.fresh(account))
            self.assertTrue(report["ok"], report["issues"])
            self.assertEqual(report["ledger_entry_count"], 12)

        # Replaying the whole batch and the snapshot job changes nothing.
        self.assertEqual(self.ingest(closes).inserted, 0)
        self.assertEqual(self.run_links(self.timestamps), 0)
        self.assertEqual(record_all_equity_snapshots(at=self.moment), 2)
        self.assertEqual(record_all_equity_snapshots(at=self.moment), 2)
        self.assertEqual(PaperEquitySnapshot.objects.count(), 2)
        self.assertTrue(verify_paper_accounts(workspace=self.workspace)["ok"])
        self.assertTrue(verify_audit_chain(workspace=self.workspace)["ok"])
