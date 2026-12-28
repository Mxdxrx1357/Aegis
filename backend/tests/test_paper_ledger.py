"""Cash ledger tests for simulated paper accounts (M5 slice A)."""

import importlib.util
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.ledger import record_initial_deposit
from apps.paper_trading.models import (
    PaperAccount,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperOrderEvent,
)
from apps.paper_trading.services import (
    adjust_account_cash,
    clone_account,
    create_account,
    place_order,
    process_pending_orders,
    reconcile_paper_account,
    reset_account,
)
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace
from tests.test_paper_oms import add_candle, make_instrument

SERVICES = "apps.paper_trading.services"


def load_migration(filename, module_name):
    path = (
        Path(__file__).resolve().parents[1]
        / "apps"
        / "paper_trading"
        / "migrations"
        / filename
    )
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PaperLedgerBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="ledger@example.com")
        self.workspace = create_workspace(name="Ledger Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def entries(self, account=None):
        account = account or self.account
        return list(
            PaperLedgerEntry.objects.filter(account=account).order_by("sequence")
        )

    def reconcile(self, account=None):
        account = account or self.account
        account.refresh_from_db()
        return reconcile_paper_account(account)


class PaperLedgerEntryTests(PaperLedgerBaseTests):
    def test_create_account_records_initial_deposit(self):
        entries = self.entries()

        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry.sequence, 1)
        self.assertEqual(entry.entry_type, PaperLedgerEntry.EntryType.INITIAL_DEPOSIT)
        self.assertEqual(entry.amount, Decimal("10000"))
        self.assertEqual(entry.balance_after, Decimal("10000"))
        self.assertEqual(entry.fee, Decimal("0"))
        self.assertEqual(entry.created_by_id, self.user.id)
        self.assertIsNone(entry.fill_id)
        self.assertIsNone(entry.order_id)
        self.assertTrue(self.reconcile()["ok"])

    def test_fill_records_one_trade_entry(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
            created_by=self.user,
        )
        fill = order.fills.get()

        entries = self.entries()
        self.assertEqual(
            [entry.entry_type for entry in entries],
            ["initial_deposit", "trade"],
        )
        trade = entries[1]
        self.assertEqual(trade.sequence, 2)
        self.assertEqual(trade.amount, Decimal("-200.2"))
        self.assertEqual(trade.balance_after, Decimal("9799.8"))
        self.assertEqual(trade.fee, Decimal("0.2"))
        self.assertEqual(trade.quantity, Decimal("2"))
        self.assertEqual(trade.price, Decimal("100"))
        self.assertEqual(trade.order_id, order.id)
        self.assertEqual(trade.fill_id, fill.id)
        self.assertEqual(fill.ledger_entry.id, trade.id)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("9799.8"))
        self.assertTrue(self.reconcile()["ok"])

        sold = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        entries = self.entries()
        self.assertEqual(len(entries), 3)
        sale = entries[2]
        self.assertEqual(sale.entry_type, PaperLedgerEntry.EntryType.TRADE)
        self.assertEqual(sale.amount, Decimal("99.9"))
        self.assertEqual(sale.balance_after, Decimal("9899.7"))
        self.assertEqual(sale.fee, Decimal("0.1"))
        self.assertEqual(sale.fill_id, sold.fills.get().id)
        self.assertTrue(self.reconcile()["ok"])

    def test_partial_fills_each_record_a_trade_entry(self):
        self.account.volume_limit_pct = Decimal("100")
        self.account.save(update_fields=["volume_limit_pct"])
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        self.assertEqual(self.entries()[-1].amount, Decimal("-100.1"))
        self.assertEqual(self.entries()[-1].balance_after, Decimal("9899.9"))

        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        entries = self.entries()
        self.assertEqual(
            [entry.sequence for entry in entries], [1, 2, 3]
        )
        self.assertEqual(entries[2].amount, Decimal("-100.1"))
        self.assertEqual(entries[2].balance_after, Decimal("9799.8"))
        self.assertEqual(entries[2].fill_id, order.fills.order_by("filled_at", "id").last().id)
        self.assertTrue(self.reconcile()["ok"])

    def test_adjustment_is_recorded_and_reconciles(self):
        adjusted = adjust_account_cash(
            account=self.account,
            amount=Decimal("250"),
            reason="Top up",
            actor=self.user,
        )
        entries = self.entries()
        self.assertEqual(len(entries), 2)
        entry = entries[1]
        self.assertEqual(entry.entry_type, PaperLedgerEntry.EntryType.ADJUSTMENT)
        self.assertEqual(entry.amount, Decimal("250"))
        self.assertEqual(entry.balance_after, Decimal("10250"))
        self.assertEqual(entry.reason, "Top up")
        self.assertEqual(entry.created_by_id, self.user.id)
        self.assertEqual(adjusted.cash, Decimal("10250"))

        report = self.reconcile()
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["computed_cash"], Decimal("10250"))
        self.assertEqual(report["stored_cash"], Decimal("10250"))
        self.assertEqual(report["net_adjustments"], Decimal("250"))
        self.assertEqual(report["ledger_entry_count"], 2)

        with self.assertRaises(ValidationError) as caught:
            adjust_account_cash(
                account=self.account,
                amount=Decimal("-20000"),
                reason="Too large",
                actor=self.user,
            )
        self.assertIn("amount", caught.exception.message_dict)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("10250"))
        self.assertEqual(len(self.entries()), 2)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.cash_adjusted"
            ).exists()
        )

    def test_reset_restarts_ledger(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        adjust_account_cash(
            account=self.account,
            amount=Decimal("100"),
            reason="Top up",
            actor=self.user,
        )
        self.assertEqual(len(self.entries()), 3)

        reset = reset_account(account=self.account, actor=self.user)

        entries = self.entries(reset)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].sequence, 1)
        self.assertEqual(
            entries[0].entry_type, PaperLedgerEntry.EntryType.INITIAL_DEPOSIT
        )
        self.assertEqual(entries[0].amount, Decimal("10000"))
        self.assertEqual(entries[0].balance_after, Decimal("10000"))
        self.assertEqual(reset.cash, Decimal("10000"))
        self.assertEqual(PaperOrder.objects.filter(account=reset).count(), 0)
        self.assertEqual(PaperFill.objects.filter(order__account=reset).count(), 0)
        self.assertTrue(self.reconcile(reset)["ok"])

    def test_clone_records_its_own_initial_deposit(self):
        cloned = clone_account(account=self.account, actor=self.user)

        entries = self.entries(cloned)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].amount, Decimal("10000"))
        self.assertEqual(entries[0].balance_after, Decimal("10000"))
        self.assertEqual(cloned.cash, Decimal("10000"))
        self.assertEqual(len(self.entries()), 1)
        self.assertTrue(self.reconcile(cloned)["ok"])

    def test_initial_deposit_requires_cash_to_match_initial_cash(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.account.refresh_from_db()
        with self.assertRaises(ValueError):
            record_initial_deposit(self.account)
        self.assertEqual(len(self.entries()), 2)

    def test_ledger_entries_are_append_only_and_constrained(self):
        entry = self.entries()[0]
        entry.amount = Decimal("1")
        with self.assertRaises(ValueError):
            entry.save()

        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperLedgerEntry.objects.create(
                account=self.account,
                sequence=1,
                entry_type=PaperLedgerEntry.EntryType.ADJUSTMENT,
                amount=Decimal("1"),
                balance_after=Decimal("10001"),
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperLedgerEntry.objects.create(
                account=self.account,
                sequence=2,
                entry_type="teleported",
                amount=Decimal("1"),
                balance_after=Decimal("10001"),
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperLedgerEntry.objects.create(
                account=self.account,
                sequence=2,
                entry_type=PaperLedgerEntry.EntryType.TRADE,
                amount=Decimal("1"),
                balance_after=Decimal("10001"),
                fee=Decimal("-1"),
            )
        self.assertEqual(len(self.entries()), 1)

    def test_failed_ledger_write_rolls_back_fill_and_cash(self):
        with patch(
            f"{SERVICES}.apply_cash_movement",
            side_effect=RuntimeError("simulated ledger crash"),
        ):
            with self.assertRaises(RuntimeError):
                place_order(
                    account=self.account,
                    instrument=self.instrument,
                    side="buy",
                    quantity=Decimal("1"),
                    client_order_id="ledger-crash-1",
                )
        self.account.refresh_from_db()
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertEqual(PaperOrderEvent.objects.count(), 0)
        self.assertEqual(PaperFill.objects.count(), 0)
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(self.account.cash, Decimal("10000"))

        retried = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            client_order_id="ledger-crash-1",
        )
        self.assertEqual(retried.status, PaperOrder.Status.FILLED)
        self.assertEqual(len(self.entries()), 2)
        self.assertEqual(self.entries()[1].amount, Decimal("-100.1"))
        self.assertTrue(self.reconcile()["ok"])

    def test_failed_adjustment_ledger_write_rolls_back(self):
        with patch(
            f"{SERVICES}.apply_cash_movement",
            side_effect=RuntimeError("simulated ledger crash"),
        ):
            with self.assertRaises(RuntimeError):
                adjust_account_cash(
                    account=self.account,
                    amount=Decimal("50"),
                    reason="Top up",
                    actor=self.user,
                )
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("10000"))
        self.assertEqual(len(self.entries()), 1)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.cash_adjusted"
            ).exists()
        )

        adjust_account_cash(
            account=self.account,
            amount=Decimal("50"),
            reason="Top up",
            actor=self.user,
        )
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("10050"))
        self.assertEqual(len(self.entries()), 2)
        self.assertTrue(self.reconcile()["ok"])


class LedgerReconciliationTests(PaperLedgerBaseTests):
    def test_missing_ledger_is_reported(self):
        PaperLedgerEntry.objects.filter(account=self.account).delete()

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch", "missing_ledger"])
        self.assertEqual(report["computed_cash"], Decimal("0"))
        self.assertEqual(report["ledger_entry_count"], 0)
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["missing_ledger"],
        )
        self.assertEqual(report["order_issues"], [])

    def test_deleted_trade_entry_reports_ledger_mismatch(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        PaperLedgerEntry.objects.filter(
            account=self.account, entry_type=PaperLedgerEntry.EntryType.TRADE
        ).delete()

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch", "ledger_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["fill_ledger_mismatch"],
        )
        self.assertEqual(report["order_issues"], [])
        self.assertEqual(report["computed_cash"], Decimal("10000"))
        self.assertEqual(report["stored_cash"], Decimal("9899.9"))

    def test_tampered_trade_amount_reports_balance_and_fill_mismatch(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        PaperLedgerEntry.objects.filter(fill=order.fills.get()).update(
            amount=Decimal("-50")
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch", "ledger_mismatch"])
        codes = {issue["code"] for issue in report["ledger_issues"]}
        self.assertEqual(codes, {"ledger_balance_mismatch", "fill_ledger_mismatch"})

    def test_tampered_balance_after_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        PaperLedgerEntry.objects.filter(fill=order.fills.get()).update(
            balance_after=Decimal("9999")
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["ledger_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["ledger_balance_mismatch"],
        )

    def test_initial_deposit_tamper_is_reported(self):
        PaperLedgerEntry.objects.filter(
            account=self.account, sequence=1
        ).update(amount=Decimal("9999"), balance_after=Decimal("9999"))

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch", "ledger_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["initial_deposit_mismatch"],
        )

    def test_sequence_gap_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        PaperLedgerEntry.objects.filter(fill=order.fills.get()).update(sequence=3)

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["ledger_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["ledger_sequence_gap"],
        )

    def test_unlinked_trade_entry_is_reported(self):
        PaperLedgerEntry.objects.create(
            account=self.account,
            sequence=2,
            entry_type=PaperLedgerEntry.EntryType.TRADE,
            amount=Decimal("5"),
            balance_after=Decimal("10005"),
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch", "ledger_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["ledger_issues"]],
            ["fill_ledger_mismatch"],
        )

    def test_adjustment_and_fill_reconcile_clean(self):
        adjust_account_cash(
            account=self.account,
            amount=Decimal("250"),
            reason="Top up",
            actor=self.user,
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )

        report = self.reconcile()

        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["order_issues"], [])
        self.assertEqual(report["ledger_issues"], [])
        self.assertEqual(report["computed_cash"], Decimal("10149.9"))
        self.assertEqual(report["stored_cash"], Decimal("10149.9"))
        self.assertEqual(report["net_adjustments"], Decimal("250"))
        self.assertEqual(report["ledger_entry_count"], 3)


class LedgerBackfillTests(PaperLedgerBaseTests):
    def _backfill(self):
        module = load_migration(
            "0014_paperledgerentry.py", "paper_cash_ledger_backfill"
        )
        return module.backfill_cash_ledger, module.BACKFILL_ADJUSTMENT_REASON

    def test_backfill_reconstructs_initial_trade_and_adjustment(self):
        # Simulate a pre-ledger account with one stored fill and an
        # unrecorded manual adjustment.
        PaperLedgerEntry.objects.filter(account=self.account).delete()
        filled_at = timezone.now()
        order = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("2"),
            status=PaperOrder.Status.FILLED,
            filled_at=filled_at,
        )
        fill = PaperFill.objects.create(
            order=order,
            quantity=Decimal("2"),
            price=Decimal("100"),
            fee=Decimal("0.2"),
            filled_at=filled_at,
        )
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=Decimal("9899.8")
        )

        backfill, adjustment_reason = self._backfill()
        backfill(django_apps, None)
        backfill(django_apps, None)

        entries = self.entries()
        self.assertEqual(
            [entry.entry_type for entry in entries],
            ["initial_deposit", "trade", "adjustment"],
        )
        self.assertEqual(
            [entry.amount for entry in entries],
            [Decimal("10000"), Decimal("-200.2"), Decimal("100")],
        )
        self.assertEqual(
            [entry.balance_after for entry in entries],
            [Decimal("10000"), Decimal("9799.8"), Decimal("9899.8")],
        )
        trade = entries[1]
        self.assertEqual(trade.fill_id, fill.id)
        self.assertEqual(trade.order_id, order.id)
        self.assertEqual(trade.fee, Decimal("0.2"))
        self.assertEqual(trade.quantity, Decimal("2"))
        self.assertEqual(trade.price, Decimal("100"))
        self.assertEqual(entries[2].reason, adjustment_reason)

        report = self.reconcile()
        self.assertEqual(report["ledger_issues"], [])
        self.assertEqual(report["computed_cash"], Decimal("9899.8"))
        self.assertEqual(report["stored_cash"], Decimal("9899.8"))
        self.assertNotIn("cash_mismatch", report["issues"])
        self.assertNotIn("ledger_mismatch", report["issues"])
        self.assertIn("missing_event_log", report["issues"])
        self.assertEqual(report["ledger_entry_count"], 3)

    def test_backfill_skips_accounts_that_already_have_a_ledger(self):
        backfill, _reason = self._backfill()
        backfill(django_apps, None)

        entries = self.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, PaperLedgerEntry.EntryType.INITIAL_DEPOSIT)


class PaperLedgerApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="ledger-owner@example.com")
        self.viewer = User.objects.create_user(email="ledger-viewer@example.com")
        self.outsider = User.objects.create_user(email="ledger-outsider@example.com")
        self.workspace = create_workspace(name="Ledger API Desk", owner=self.owner)
        add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.owner,
        )
        self.client = APIClient()

    def ledger_url(self):
        return reverse(
            "paper_trading:account-ledger",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
            },
        )

    def test_ledger_list_returns_ordered_entries_for_members_and_viewers(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            created_by=self.owner,
        )
        fill = order.fills.get()
        adjust_account_cash(
            account=self.account,
            amount=Decimal("25"),
            reason="Fee rebate",
            actor=self.owner,
        )

        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.ledger_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [entry["sequence"] for entry in response.data], [1, 2, 3]
        )
        self.assertEqual(
            [entry["entry_type"] for entry in response.data],
            ["initial_deposit", "trade", "adjustment"],
        )
        trade = response.data[1]
        self.assertEqual(trade["order_id"], str(order.id))
        self.assertEqual(trade["fill_id"], str(fill.id))
        self.assertEqual(trade["fee"], "0.1000000000")
        self.assertEqual(trade["quantity"], "1.000000000000")
        self.assertEqual(trade["balance_after"], "9899.9000000000")
        adjustment = response.data[2]
        self.assertEqual(adjustment["amount"], "25.0000000000")
        self.assertEqual(adjustment["reason"], "Fee rebate")
        self.assertEqual(adjustment["balance_after"], "9924.9000000000")
        self.assertEqual(adjustment["created_by_id"], str(self.owner.id))

    def test_ledger_list_is_workspace_scoped_and_restarts_after_reset(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        reset_account(account=self.account, actor=self.owner)

        self.client.force_authenticate(user=self.owner)
        response = self.client.get(self.ledger_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["entry_type"], "initial_deposit")
        self.assertEqual(response.data[0]["sequence"], 1)
        self.assertEqual(response.data[0]["amount"], "10000.0000000000")

        self.client.force_authenticate(user=self.outsider)
        hidden = self.client.get(self.ledger_url())
        self.assertEqual(hidden.status_code, status.HTTP_404_NOT_FOUND)
