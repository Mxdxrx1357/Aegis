"""Tests for the read-only autonomous paper-operation status (P1-C).

``paper_operations_status`` reports accounts and pause reasons, link lag and
errors, open orders, open alerts, the paper scheduled jobs and reconciliation
state, plus the issues that make the workspace ``degraded`` or ``halted``.
The endpoint is read-only for workspace members and hidden from outsiders.
"""

import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status as http_status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.integrity import RECONCILIATION_PAUSE_PREFIX
from apps.paper_trading.models import (
    PaperAccount,
    PaperOrder,
    PaperRiskDecision,
    PaperStrategyLink,
    PaperTradingControl,
)
from apps.paper_trading.operations_status import paper_operations_status
from apps.paper_trading.services import ACCOUNT_DAILY_LOSS_REASON
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, AuditLog, Membership, ScheduledJobRun
from apps.workspaces.services import create_workspace, raise_alert, resolve_alerts

PENDING_JOB = "apps.paper_trading.tasks.process_paper_pending_orders"
CATCH_UP_JOB = "apps.paper_trading.tasks.catch_up_paper_strategy_links"
RECONCILE_JOB = "apps.paper_trading.tasks.reconcile_paper_accounts"
RUNNING = ScheduledJobRun.Status.RUNNING
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED
FAILED = ScheduledJobRun.Status.FAILED
DEAD_LETTER = ScheduledJobRun.Status.DEAD_LETTER


class PaperOperationsStatusTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.user = User.objects.create_user(email="opsstatus@example.com")
        self.workspace = create_workspace(name="Ops Status Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("10"),
        )
        self.account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        self.version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.user,
        )
        self.link = PaperStrategyLink.objects.create(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )

    def status(self):
        return paper_operations_status(self.workspace, now=self.now)

    def codes(self, result):
        return [issue["code"] for issue in result["issues"]]

    def make_job_run(self, name, *, status_value=SUCCEEDED, started_ago=10, finished_ago=None, lease_expires_at=None, **extra):
        started = self.now - timedelta(seconds=started_ago)
        finished = (
            self.now - timedelta(seconds=finished_ago)
            if finished_ago is not None
            else None
        )
        if lease_expires_at is None:
            lease_expires_at = started + timedelta(seconds=300)
        return ScheduledJobRun.objects.create(
            name=name,
            status=status_value,
            attempt=1,
            worker="test",
            started_at=started,
            heartbeat_at=started,
            lease_expires_at=lease_expires_at,
            finished_at=finished,
            **extra,
        )

    def set_account(self, **fields):
        PaperAccount.objects.filter(pk=self.account.pk).update(**fields)

    def set_link(self, **fields):
        PaperStrategyLink.objects.filter(pk=self.link.pk).update(**fields)

    def test_fresh_workspace_is_ok_and_empty(self):
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["issues"], [])
        self.assertFalse(result["auto_trading_paused"])
        self.assertEqual(result["workspace_id"], str(self.workspace.id))
        self.assertEqual(
            result["summary"]["accounts"],
            {
                "total": 1,
                "active": 1,
                "paused": 0,
                "auto_paused": 0,
                "manually_paused": 0,
                "reconciliation_paused": 0,
            },
        )
        self.assertEqual(
            result["summary"]["links"],
            {"total": 1, "active": 1, "auto_paused": 0, "with_errors": 0, "lagging": 0},
        )
        self.assertEqual(result["summary"]["open_orders"], 0)
        self.assertEqual(
            result["summary"]["jobs"],
            {"tracked": 0, "overdue": 0, "dead_letter": 0, "stale": 0},
        )
        self.assertIsNone(result["reconciliation"]["job"])
        self.assertIsNone(result["reconciliation"]["last_success_at"])
        self.assertEqual(result["reconciliation"]["paused_accounts"], [])
        self.assertEqual(result["jobs"]["tracked"], [])
        self.assertEqual(len(result["accounts"]), 1)
        self.assertEqual(len(result["links"]), 1)

    def test_workspace_kill_switch_is_a_warning_and_shown(self):
        PaperTradingControl.objects.create(
            workspace=self.workspace, auto_trading_paused=True, paused_at=self.now
        )
        result = self.status()
        self.assertTrue(result["auto_trading_paused"])
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["workspace_auto_trading_paused"])
        self.assertEqual(result["issues"][0]["severity"], "warning")

    def test_manual_account_pause_is_a_warning(self):
        self.set_account(trading_paused=True, paused_at=self.now)
        result = self.status()
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["account_manually_paused"])
        row = result["accounts"][0]
        self.assertTrue(row["paused"])
        self.assertEqual(row["pause_kind"], "manual")
        self.assertEqual(result["summary"]["accounts"]["paused"], 1)
        self.assertEqual(result["summary"]["accounts"]["manually_paused"], 1)
        self.assertEqual(result["summary"]["accounts"]["auto_paused"], 0)

    def test_auto_paused_account_is_critical(self):
        self.set_account(
            auto_paused=True,
            auto_pause_reason=ACCOUNT_DAILY_LOSS_REASON,
            auto_paused_at=self.now,
        )
        result = self.status()
        self.assertEqual(result["status"], "halted")
        self.assertEqual(self.codes(result), ["account_auto_paused"])
        self.assertEqual(result["issues"][0]["severity"], "critical")
        self.assertEqual(result["accounts"][0]["pause_kind"], "auto")
        self.assertIn(ACCOUNT_DAILY_LOSS_REASON, result["accounts"][0]["pause_reason"])
        self.assertEqual(result["summary"]["accounts"]["auto_paused"], 1)
        self.assertEqual(result["summary"]["accounts"]["reconciliation_paused"], 0)

    def test_reconciliation_pause_is_critical_and_lists_reason(self):
        reason = RECONCILIATION_PAUSE_PREFIX + "cash_mismatch"
        self.set_account(
            auto_paused=True, auto_pause_reason=reason, auto_paused_at=self.now
        )
        result = self.status()
        self.assertEqual(result["status"], "halted")
        self.assertEqual(self.codes(result), ["account_reconciliation_paused"])
        self.assertEqual(result["reconciliation"]["paused_accounts"], [
            {
                "account_id": str(self.account.id),
                "name": "Main",
                "reason": reason,
            }
        ])
        self.assertEqual(result["summary"]["accounts"]["reconciliation_paused"], 1)
        self.assertEqual(result["accounts"][0]["pause_kind"], "reconciliation")

    def test_inactive_and_archived_accounts_do_not_raise_issues(self):
        PaperAccount.objects.create(
            workspace=self.workspace,
            name="Dormant",
            initial_cash=Decimal("1000"),
            cash=Decimal("1000"),
            is_active=False,
            auto_paused=True,
            auto_pause_reason=ACCOUNT_DAILY_LOSS_REASON,
            archived_at=self.now,
            created_by=self.user,
        )
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["accounts"]["total"], 2)
        self.assertEqual(result["summary"]["accounts"]["active"], 1)
        self.assertEqual(result["summary"]["accounts"]["paused"], 0)
        rows = {row["name"]: row for row in result["accounts"]}
        self.assertTrue(rows["Dormant"]["archived"])
        self.assertEqual(rows["Dormant"]["pause_kind"], "auto")

    def test_link_states_are_reported_as_warnings(self):
        self.set_link(
            auto_paused=True,
            auto_pause_reason="Auto-paused: worker lag.",
            auto_paused_at=self.now,
        )
        result = self.status()
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["link_auto_paused"])
        self.assertEqual(result["summary"]["links"]["auto_paused"], 1)
        self.assertTrue(result["links"][0]["auto_paused"])

        self.set_link(
            auto_paused=False,
            auto_pause_reason="",
            last_error="Sandbox failed.",
            lag_count=2,
        )
        result = self.status()
        self.assertEqual(self.codes(result), ["link_error", "link_lagging"])
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["summary"]["links"]["with_errors"], 1)
        self.assertEqual(result["summary"]["links"]["lagging"], 1)
        self.assertEqual(result["summary"]["links"]["auto_paused"], 0)
        self.assertEqual(result["links"][0]["lag_count"], 2)
        self.assertEqual(result["links"][0]["last_error"], "Sandbox failed.")

    def test_worker_lag_pause_reports_last_error_as_reason(self):
        # Worker-lag auto-pause stores its reason in last_error, not
        # auto_pause_reason; the status falls back to it.
        self.set_link(
            auto_paused=True,
            auto_pause_reason="",
            auto_paused_at=self.now,
            last_error="Auto-paused: worker lag.",
            lag_count=3,
        )
        result = self.status()
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["link_auto_paused"])
        self.assertIn("Auto-paused: worker lag.", result["issues"][0]["message"])
        self.assertEqual(
            result["links"][0]["auto_pause_reason"], "Auto-paused: worker lag."
        )
        self.assertEqual(result["links"][0]["last_error"], "Auto-paused: worker lag.")
        self.assertEqual(result["summary"]["links"]["auto_paused"], 1)

    def test_link_stale_processing_claim_is_reported(self):
        self.set_link(
            processing_candle_at=self.now,
            processing_started_at=self.now - timedelta(days=1),
        )
        result = self.status()
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["link_processing_stale"])
        self.assertTrue(result["links"][0]["stale_claim"])
        # A fresh claim is normal and is not an issue.
        self.set_link(processing_started_at=self.now - timedelta(seconds=1))
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["issues"], [])
        self.assertFalse(result["links"][0]["stale_claim"])

    def test_inactive_link_states_are_not_issues(self):
        self.set_link(
            is_active=False,
            auto_paused=True,
            auto_pause_reason="Auto-paused: worker lag.",
            last_error="Sandbox failed.",
            lag_count=3,
            processing_candle_at=self.now,
            processing_started_at=self.now - timedelta(days=1),
        )
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["links"]["active"], 0)

    def test_overdue_paper_job_halts_status_with_threshold_details(self):
        self.make_job_run(PENDING_JOB, started_ago=600, finished_ago=590)
        result = self.status()
        self.assertEqual(result["status"], "halted")
        self.assertEqual(self.codes(result), ["job_overdue"])
        issue = result["issues"][0]
        self.assertEqual(issue["job"], PENDING_JOB)
        self.assertEqual(result["jobs"]["overdue"], [PENDING_JOB])
        row = result["jobs"]["tracked"][0]
        self.assertTrue(row["overdue"])
        self.assertEqual(row["threshold_seconds"], 180)
        self.assertEqual(row["overdue_for_seconds"], 590)
        self.assertEqual(result["summary"]["jobs"], {
            "tracked": 1,
            "overdue": 1,
            "dead_letter": 0,
            "stale": 0,
        })
        # A fresh run clears the issue.
        self.make_job_run(PENDING_JOB, started_ago=20, finished_ago=10)
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["jobs"]["overdue"], [])
        self.assertEqual(len(result["jobs"]["tracked"]), 1)
        self.assertFalse(result["jobs"]["tracked"][0]["overdue"])

    def test_dead_lettered_reconcile_job_is_reported(self):
        self.make_job_run(
            RECONCILE_JOB,
            status_value=DEAD_LETTER,
            started_ago=600,
            finished_ago=590,
            error="RuntimeError: boom",
        )
        result = self.status()
        self.assertEqual(result["status"], "halted")
        self.assertEqual(self.codes(result), ["job_dead_letter"])
        self.assertEqual(result["jobs"]["dead_letter"], [RECONCILE_JOB])
        self.assertEqual(result["jobs"]["overdue"], [])
        self.assertEqual(result["reconciliation"]["job"]["status"], DEAD_LETTER)
        self.assertTrue(result["reconciliation"]["job"]["overdue"] is False)
        self.assertEqual(result["reconciliation"]["job"]["error"], "RuntimeError: boom")
        self.assertIsNone(result["reconciliation"]["last_success_at"])

    def test_stale_running_job_is_a_warning_until_it_becomes_overdue(self):
        self.make_job_run(
            CATCH_UP_JOB,
            status_value=RUNNING,
            started_ago=60,
            lease_expires_at=self.now - timedelta(seconds=10),
        )
        result = self.status()
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(self.codes(result), ["job_stale"])
        self.assertEqual(result["jobs"]["stale"], [CATCH_UP_JOB])
        self.assertEqual(result["jobs"]["overdue"], [])
        self.assertEqual(result["summary"]["jobs"]["stale"], 1)

    def test_reconciliation_job_reports_latest_status_and_last_success(self):
        last_success = self.now - timedelta(minutes=5)
        ScheduledJobRun.objects.create(
            name=RECONCILE_JOB,
            status=SUCCEEDED,
            attempt=1,
            worker="test",
            started_at=last_success - timedelta(seconds=2),
            heartbeat_at=last_success - timedelta(seconds=2),
            lease_expires_at=last_success + timedelta(minutes=5),
            finished_at=last_success,
        )
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(
            result["reconciliation"]["last_success_at"], last_success.isoformat()
        )
        self.assertEqual(result["reconciliation"]["job"]["status"], SUCCEEDED)
        self.assertFalse(result["reconciliation"]["job"]["overdue"])
        # A later failed attempt is shown as the latest run; the last
        # successful reconciliation timestamp is kept.
        self.make_job_run(
            RECONCILE_JOB, status_value=FAILED, started_ago=10, finished_ago=5,
            error="OperationalError: db",
        )
        result = self.status()
        self.assertEqual(result["reconciliation"]["job"]["status"], FAILED)
        self.assertEqual(result["reconciliation"]["job"]["error"], "OperationalError: db")
        self.assertEqual(
            result["reconciliation"]["last_success_at"], last_success.isoformat()
        )
        self.assertEqual(result["jobs"]["dead_letter"], [])
        self.assertEqual(result["jobs"]["overdue"], [])

    def test_open_alerts_are_listed_counted_and_flagged_by_severity(self):
        critical = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary="Account auto-paused",
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        warning = raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="Link failed",
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.TEST,
            summary="Test alert",
            source_type="test",
            source_id="test",
        )
        result = self.status()
        self.assertEqual(result["status"], "halted")
        self.assertIn("open_critical_alerts", self.codes(result))
        self.assertIn("open_warning_alerts", self.codes(result))
        self.assertEqual(
            result["summary"]["alerts"],
            {"open": 3, "critical": 1, "warning": 1, "info": 1},
        )
        listed = {row["id"]: row for row in result["alerts"]}
        self.assertEqual(listed[str(critical.id)]["severity"], "critical")
        self.assertEqual(listed[str(warning.id)]["severity"], "warning")
        self.assertEqual(listed[str(warning.id)]["kind"], Alert.Kind.LINK_FAILURE)
        # Resolving the critical alert removes the critical issue.
        resolve_alerts(
            workspace=self.workspace,
            source_type="paper_account",
            source_id=str(self.account.id),
            kind=Alert.Kind.SAFETY_PAUSE,
        )
        result = self.status()
        self.assertNotIn("open_critical_alerts", self.codes(result))
        self.assertIn("open_warning_alerts", self.codes(result))
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["summary"]["alerts"]["open"], 2)

    def test_open_orders_count_pending_and_partially_filled_only(self):
        common = dict(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            created_by=self.user,
        )
        PaperOrder.objects.create(status=PaperOrder.Status.PENDING, **common)
        PaperOrder.objects.create(status=PaperOrder.Status.PARTIALLY_FILLED, **common)
        PaperOrder.objects.create(
            status=PaperOrder.Status.FILLED,
            filled_at=self.now,
            **common,
        )
        PaperOrder.objects.create(status=PaperOrder.Status.CANCELLED, **common)
        PaperOrder.objects.create(status=PaperOrder.Status.REJECTED, **common)
        result = self.status()
        self.assertEqual(result["summary"]["open_orders"], 2)
        self.assertEqual(result["status"], "ok")

    def test_status_is_read_only(self):
        self.make_job_run(PENDING_JOB, started_ago=600, finished_ago=590)
        self.set_account(
            auto_paused=True,
            auto_pause_reason=RECONCILIATION_PAUSE_PREFIX + "cash_mismatch",
        )
        self.set_link(last_error="Sandbox failed.", lag_count=2)
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.WORKER_LAG,
            summary="Lagging",
            source_type="paper_strategy_link",
            source_id=str(self.link.id),
        )
        before = {
            "alerts": Alert.objects.count(),
            "audit": AuditLog.objects.count(),
            "decisions": PaperRiskDecision.objects.count(),
            "runs": ScheduledJobRun.objects.count(),
        }
        result = self.status()
        self.assertEqual(result["status"], "halted")
        after = {
            "alerts": Alert.objects.count(),
            "audit": AuditLog.objects.count(),
            "decisions": PaperRiskDecision.objects.count(),
            "runs": ScheduledJobRun.objects.count(),
        }
        self.assertEqual(before, after)
        self.assertEqual(result["summary"]["alerts"]["open"], 1)

    def test_other_workspace_state_is_not_included(self):
        other = create_workspace(
            name="Other Desk",
            owner=User.objects.create_user(email="other-ops@example.com"),
        )
        other_account = PaperAccount.objects.create(
            workspace=other,
            name="Other Main",
            initial_cash=Decimal("1000"),
            cash=Decimal("1000"),
            auto_paused=True,
            auto_pause_reason=ACCOUNT_DAILY_LOSS_REASON,
        )
        PaperOrder.objects.create(
            account=other_account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            status=PaperOrder.Status.PENDING,
        )
        raise_alert(
            workspace=other,
            kind=Alert.Kind.SAFETY_PAUSE,
            summary="Other pause",
            source_type="paper_account",
            source_id=str(other_account.id),
        )
        result = self.status()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["open_orders"], 0)
        self.assertEqual(result["summary"]["alerts"]["open"], 0)
        self.assertEqual(len(result["accounts"]), 1)


class PaperOperationsStatusApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="ops-api-owner@example.com")
        self.workspace = create_workspace(name="Ops API Desk", owner=self.owner)
        self.url = reverse(
            "paper_trading:operations-status", kwargs={"workspace_id": self.workspace.id}
        )
        self.client = APIClient()

    def test_owner_and_viewer_can_read_status(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["workspace_id"], str(self.workspace.id))
        for key in (
            "generated_at",
            "auto_trading_paused",
            "issues",
            "summary",
            "accounts",
            "links",
            "alerts",
            "jobs",
            "reconciliation",
        ):
            self.assertIn(key, response.data)
        self.assertEqual(response.data["jobs"]["dead_letter"], [])

        viewer = User.objects.create_user(email="ops-api-viewer@example.com")
        Membership.objects.create(
            workspace=self.workspace, user=viewer, role=Membership.Role.VIEWER
        )
        self.client.force_authenticate(user=viewer)
        self.assertEqual(self.client.get(self.url).status_code, http_status.HTTP_200_OK)

    def test_outsider_gets_not_found_and_write_methods_are_rejected(self):
        outsider = User.objects.create_user(email="ops-api-outsider@example.com")
        self.client.force_authenticate(user=outsider)
        self.assertEqual(
            self.client.get(self.url).status_code, http_status.HTTP_404_NOT_FOUND
        )
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.post(self.url, {}).status_code,
            http_status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_endpoint_reflects_workspace_state(self):
        PaperTradingControl.objects.create(
            workspace=self.workspace, auto_trading_paused=True
        )
        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, http_status.HTTP_200_OK)
        self.assertTrue(response.data["auto_trading_paused"])
        self.assertEqual(response.data["status"], "degraded")
        self.assertEqual(
            [issue["code"] for issue in response.data["issues"]],
            ["workspace_auto_trading_paused"],
        )