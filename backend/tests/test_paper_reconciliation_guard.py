"""Tests for scheduled paper reconciliation with automatic halt and resume (P0-B)."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import F
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.journal.models import JournalEvent
from apps.paper_trading.integrity import (
    RECONCILIATION_PAUSE_PREFIX,
    evaluate_paper_reconciliation,
)
from apps.paper_trading.models import PaperAccount, PaperOrder, PaperStrategyLink
from apps.paper_trading.services import (
    ACCOUNT_DRAWDOWN_REASON,
    create_account,
    create_strategy_link,
    place_order,
    set_account_trading_paused,
)
from apps.paper_trading.tasks import reconcile_paper_accounts
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.jobs import SUCCEEDED
from apps.workspaces.models import Alert, AuditLog, ScheduledJobRun
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import add_candle, make_instrument

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


class ReconciliationGuardBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="guard@example.com")
        self.workspace = create_workspace(name="Guard Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        add_candle(self.instrument, 105, hour=1)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def tamper_cash(self, account=None, amount=Decimal("100")):
        account = account or self.account
        PaperAccount.objects.filter(pk=account.pk).update(cash=F("cash") - amount)

    def restore_cash(self, account=None, amount=Decimal("100")):
        account = account or self.account
        PaperAccount.objects.filter(pk=account.pk).update(cash=F("cash") + amount)

    def refresh(self, account=None):
        account = account or self.account
        account.refresh_from_db()
        return account

    def make_link(self):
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
        PaperStrategyLink.objects.filter(pk=link.pk).update(last_candle_at=START)
        link.refresh_from_db()
        return link


class ReconciliationGuardTests(ReconciliationGuardBaseTests):
    def test_clean_account_is_left_alone(self):
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["checked"], 1)
        self.assertEqual(report["clean"], 1)
        self.assertEqual(report["paused"], 0)
        self.assertEqual(report["resumed"], 0)
        entry = report["accounts"][0]
        self.assertEqual(entry["account_id"], str(self.account.id))
        self.assertEqual(entry["action"], "clean")
        self.assertEqual(entry["issues"], [])
        self.assertTrue(entry["ok"])
        account = self.refresh()
        self.assertFalse(account.auto_paused)
        self.assertFalse(account.trading_paused)
        self.assertFalse(
            AuditLog.objects.filter(action="paper_account.auto_paused").exists()
        )

    def test_tampered_cash_pauses_account_blocks_risk_and_raises_alert(self):
        self.tamper_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertFalse(report["ok"])
        self.assertEqual(report["with_issues"], 1)
        self.assertEqual(report["paused"], 1)
        entry = report["accounts"][0]
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["issues"], ["cash_mismatch"])
        self.assertEqual(entry["action"], "paused")

        account = self.refresh()
        self.assertTrue(account.auto_paused)
        self.assertEqual(
            account.auto_pause_reason,
            RECONCILIATION_PAUSE_PREFIX + "cash_mismatch",
        )
        self.assertIsNotNone(account.auto_paused_at)

        audit = AuditLog.objects.get(action="paper_account.auto_paused")
        self.assertEqual(audit.target_id, str(self.account.id))
        self.assertIsNone(audit.actor_id)
        self.assertIn("cash_mismatch", audit.metadata["reason"])

        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        self.assertFalse(alert.is_resolved)
        self.assertIn("reconciliation", alert.summary.lower())
        self.assertIn("cash_mismatch", alert.detail)

        with self.assertRaises(ValidationError):
            place_order(
                account=account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        self.assertEqual(PaperOrder.objects.filter(account=self.account).count(), 0)

        # A second run does not pause twice or duplicate the audit entry.
        again = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(again["paused"], 0)
        self.assertEqual(again["accounts"][0]["action"], "halted")
        self.assertEqual(
            AuditLog.objects.filter(action="paper_account.auto_paused").count(), 1
        )
        self.assertEqual(Alert.objects.filter(kind=Alert.Kind.SAFETY_PAUSE).count(), 1)

    def test_journal_only_mismatch_pauses_with_updated_reason(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        fill_event = JournalEvent.objects.get(
            event_type="fill.recorded", payload__order_id=str(order.id)
        )
        payload = dict(fill_event.payload)
        payload["quantity"] = "2"
        JournalEvent.objects.filter(pk=fill_event.pk).update(payload=payload)

        report = evaluate_paper_reconciliation(workspace=self.workspace)
        entry = report["accounts"][0]
        self.assertEqual(entry["issues"], ["filled_quantity_mismatch"])
        self.assertEqual(entry["action"], "paused")
        self.assertEqual(
            self.refresh().auto_pause_reason,
            RECONCILIATION_PAUSE_PREFIX + "filled_quantity_mismatch",
        )

        # If the issue changes, the stored reason follows the current codes.
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=F("cash") - Decimal("5")
        )
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["paused"], 0)
        self.assertEqual(report["accounts"][0]["action"], "halted")
        self.assertEqual(
            report["accounts"][0]["issues"],
            ["cash_mismatch", "filled_quantity_mismatch"],
        )
        self.assertEqual(
            self.refresh().auto_pause_reason,
            RECONCILIATION_PAUSE_PREFIX + "cash_mismatch, filled_quantity_mismatch",
        )
        self.assertEqual(
            AuditLog.objects.filter(action="paper_account.auto_paused").count(), 2
        )

    def test_repair_resumes_account_resolves_alert_and_skips_paused_window(self):
        link = self.make_link()
        self.tamper_cash()
        evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(self.refresh().auto_paused)

        self.restore_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["clean"], 1)
        self.assertEqual(report["resumed"], 1)
        self.assertEqual(report["accounts"][0]["action"], "resumed")

        account = self.refresh()
        self.assertFalse(account.auto_paused)
        self.assertFalse(account.trading_paused)
        self.assertEqual(account.auto_pause_reason, "")
        self.assertIsNone(account.auto_paused_at)

        audit = AuditLog.objects.get(action="paper_account.auto_resumed")
        self.assertEqual(audit.target_id, str(self.account.id))
        self.assertIn("reconciliation", audit.metadata["reason"])
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        self.assertTrue(alert.is_resolved)
        self.assertIsNotNone(alert.resolved_at)

        # The halted window is not traded: the link jumps to the newest candle.
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=1))

        # Once resumed the account can trade again and reconciles cleanly.
        order = place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)

        third = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(third["ok"])
        self.assertEqual(third["resumed"], 0)
        self.assertEqual(third["accounts"][0]["action"], "clean")

    def test_manual_kill_switch_is_never_replaced_or_resumed(self):
        self.tamper_cash()
        set_account_trading_paused(
            account=self.account, paused=True, actor=self.user
        )
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["accounts"][0]["action"], "manual_pause")
        account = self.refresh()
        self.assertTrue(account.trading_paused)
        self.assertFalse(account.auto_paused)
        self.assertEqual(account.auto_pause_reason, "")
        self.assertFalse(
            AuditLog.objects.filter(action="paper_account.auto_paused").exists()
        )

        self.restore_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["resumed"], 0)
        self.assertEqual(report["accounts"][0]["action"], "manual_pause")
        account = self.refresh()
        self.assertTrue(account.trading_paused)
        self.assertFalse(account.auto_paused)

    def test_other_auto_pause_reason_is_kept(self):
        PaperAccount.objects.filter(pk=self.account.pk).update(
            auto_paused=True,
            auto_pause_reason=ACCOUNT_DRAWDOWN_REASON,
            auto_paused_at=timezone.now(),
        )
        self.tamper_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["accounts"][0]["action"], "already_paused")
        self.assertEqual(report["accounts"][0]["issues"], ["cash_mismatch"])
        account = self.refresh()
        self.assertTrue(account.auto_paused)
        self.assertEqual(account.auto_pause_reason, ACCOUNT_DRAWDOWN_REASON)

        # Repairing the data does not clear a pause owned by another rule.
        self.restore_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["resumed"], 0)
        self.assertEqual(self.refresh().auto_pause_reason, ACCOUNT_DRAWDOWN_REASON)

    def test_rolled_back_manual_pause_then_reconciliation_resumes_normally(self):
        # Manual resume clears an automatic pause; a clean account stays clean.
        self.tamper_cash()
        evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(self.refresh().auto_paused)
        self.restore_cash()
        set_account_trading_paused(
            account=self.account, paused=False, actor=self.user
        )
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["resumed"], 0)
        self.assertEqual(report["accounts"][0]["action"], "clean")
        self.assertFalse(self.refresh().auto_paused)

    def test_account_without_journal_history_is_only_checked_against_its_tables(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        JournalEvent.objects.filter(workspace=self.workspace).delete()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertTrue(report["ok"])
        self.assertEqual(report["accounts"][0]["action"], "clean")
        self.assertEqual(report["accounts"][0]["issues"], [])
        self.assertFalse(self.refresh().auto_paused)

        # A stored-table problem on a legacy account still halts it.
        self.tamper_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["accounts"][0]["issues"], ["cash_mismatch"])
        self.assertEqual(report["accounts"][0]["action"], "paused")

    def test_workspace_scope_and_inactive_accounts(self):
        other_user = User.objects.create_user(email="other-guard@example.com")
        other_workspace = create_workspace(name="Other Desk", owner=other_user)
        other_account = create_account(
            workspace=other_workspace,
            name="Other",
            initial_cash=Decimal("5000"),
            created_by=other_user,
        )
        self.tamper_cash(other_account, amount=Decimal("50"))

        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["checked"], 1)
        self.assertTrue(report["ok"])
        self.assertFalse(self.refresh(other_account).auto_paused)

        report = evaluate_paper_reconciliation()
        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["paused"], 1)
        self.assertFalse(report["ok"])
        self.assertTrue(self.refresh(other_account).auto_paused)
        self.assertFalse(self.refresh().auto_paused)

        PaperAccount.objects.filter(pk=other_account.pk).update(
            is_active=False,
            auto_paused=False,
            auto_pause_reason="",
            auto_paused_at=None,
        )
        report = evaluate_paper_reconciliation(workspace=other_workspace)
        self.assertEqual(report["checked"], 0)
        self.assertTrue(report["ok"])

    def test_drawdown_still_holds_the_account_after_reconciliation_resume(self):
        PaperAccount.objects.filter(pk=self.account.pk).update(
            peak_equity=Decimal("20000"), max_drawdown_pct=Decimal("10")
        )
        self.tamper_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["paused"], 1)
        self.assertTrue(
            self.refresh().auto_pause_reason.startswith(RECONCILIATION_PAUSE_PREFIX)
        )

        self.restore_cash()
        report = evaluate_paper_reconciliation(workspace=self.workspace)
        self.assertEqual(report["resumed"], 1)
        account = self.refresh()
        self.assertTrue(account.auto_paused)
        self.assertEqual(account.auto_pause_reason, ACCOUNT_DRAWDOWN_REASON)
        actions = list(
            AuditLog.objects.filter(
                target_id=str(self.account.id),
                action__in=[
                    "paper_account.auto_paused",
                    "paper_account.auto_resumed",
                ],
            )
            .order_by("sequence")
            .values_list("action", flat=True)
        )
        self.assertEqual(
            actions,
            [
                "paper_account.auto_paused",
                "paper_account.auto_resumed",
                "paper_account.auto_paused",
            ],
        )


class ReconciliationGuardTaskTests(ReconciliationGuardBaseTests):
    def test_beat_entry_and_queue_routing(self):
        entry = settings.CELERY_BEAT_SCHEDULE["reconcile-paper-accounts"]
        self.assertEqual(
            entry["task"], "apps.paper_trading.tasks.reconcile_paper_accounts"
        )
        self.assertEqual(entry["schedule"], 300.0)
        from config.celery import app

        routed = app.amqp.router.route({}, entry["task"])
        self.assertEqual(routed["queue"].name, "default")

    def test_task_halts_records_and_resumes_through_the_job_ledger(self):
        original_cash = self.account.cash
        self.tamper_cash()

        result = reconcile_paper_accounts()
        self.assertEqual(result["paused"], 1)
        self.assertFalse(result["ok"])
        self.assertTrue(self.refresh().auto_paused)
        name = "apps.paper_trading.tasks.reconcile_paper_accounts"
        run = ScheduledJobRun.objects.get(name=name)
        self.assertEqual(run.status, SUCCEEDED)
        self.assertIn("paused", str(run.result))

        PaperAccount.objects.filter(pk=self.account.pk).update(cash=original_cash)
        result = reconcile_paper_accounts()
        self.assertEqual(result["resumed"], 1)
        self.assertTrue(result["ok"])
        self.assertFalse(self.refresh().auto_paused)
        self.assertEqual(ScheduledJobRun.objects.filter(name=name).count(), 2)
        self.assertEqual(
            list(
                ScheduledJobRun.objects.filter(name=name).values_list(
                    "status", flat=True
                )
            ),
            [SUCCEEDED, SUCCEEDED],
        )
