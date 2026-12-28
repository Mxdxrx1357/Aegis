"""Reconciliation and crash/restart tests for the simulated OMS (M4 slice B)."""

import importlib.util
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.ledger import apply_cash_movement
from apps.paper_trading.models import (
    PaperAccount,
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperOrderEvent,
)
from apps.paper_trading.services import (
    cancel_order,
    create_account,
    place_order,
    process_pending_orders,
    reconcile_paper_account,
)
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace
from tests.test_paper_oms import add_candle, event_types, make_instrument

SERVICES = "apps.paper_trading.services"


class PaperReconciliationBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="recon@example.com")
        self.workspace = create_workspace(name="Recon Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def reconcile(self):
        self.account.refresh_from_db()
        return reconcile_paper_account(self.account)


class PaperReconciliationTests(PaperReconciliationBaseTests):
    def test_clean_reconciliation_across_all_order_states(self):
        self.account.volume_limit_pct = Decimal("100")
        self.account.save(update_fields=["volume_limit_pct"])

        filled = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        pending = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=Decimal("200"),
                limit_price=Decimal("60000"),
            )
        rejected = PaperOrder.objects.exclude(
            pk__in=[filled.pk, pending.pk]
        ).get()

        partial = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("105"),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(partial.status, PaperOrder.Status.PARTIALLY_FILLED)
        cancelled = cancel_order(account=self.account, order=partial, actor=self.user)

        expiring = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("80"),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        PaperOrder.objects.filter(pk=expiring.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(process_pending_orders(account=self.account), 1)
        expiring.refresh_from_db()
        self.assertEqual(expiring.status, PaperOrder.Status.EXPIRED)

        report = self.reconcile()

        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["order_issues"], [])
        self.assertEqual(report["stored_cash"], report["computed_cash"])
        self.assertEqual(report["order_count"], 5)
        self.assertEqual(report["event_count"], 5 + 4 + 5 + 6 + 5)
        self.assertEqual(report["ledger_entry_count"], 3)
        self.assertEqual(report["ledger_issues"], [])
        self.assertEqual(report["net_adjustments"], Decimal("0"))
        self.assertEqual(report["fill_count"], 2)
        self.assertEqual(report["buy_count"], 2)
        self.assertEqual(report["open_orders"], 1)
        self.assertEqual(report["pending_orders"], 1)
        self.assertEqual(report["filled_orders"], 1)
        self.assertEqual(report["partially_filled_orders"], 0)
        self.assertEqual(report["rejected_orders"], 1)
        self.assertEqual(report["cancelled_orders"], 1)
        self.assertEqual(report["expired_orders"], 1)
        # 100 * 1.001 for the filled market buy + 105 * 1.001 for the partial fill.
        self.assertEqual(
            report["computed_cash"],
            Decimal("10000") - Decimal("100.1") - Decimal("105.105"),
        )
        self.assertEqual(filled.events.count(), 5)
        self.assertEqual(rejected.events.count(), 5)
        self.assertEqual(cancelled.events.count(), 6)

    def test_cash_tamper_reports_cash_mismatch_only(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.account.refresh_from_db()
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=self.account.cash + Decimal("5")
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["cash_mismatch"])
        self.assertEqual(report["order_issues"], [])
        self.assertEqual(report["cash_difference"], Decimal("5.0000000000"))

    def test_tampered_fill_reports_order_and_fill_event_mismatch(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        fill = order.fills.get()
        PaperFill.objects.filter(pk=fill.pk).update(quantity=Decimal("1"))
        # Keep cash and the ledger in step with the tampered fill so only the
        # order and its fill event are inconsistent.
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=Decimal("10000") - Decimal("100") - Decimal("0.2")
        )
        PaperLedgerEntry.objects.filter(fill=fill).update(
            quantity=Decimal("1"),
            amount=Decimal("-100.2"),
            balance_after=Decimal("9899.8"),
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["issues"], ["fill_event_mismatch", "order_fill_mismatch"]
        )
        codes = {issue["code"] for issue in report["order_issues"]}
        self.assertEqual(codes, {"filled_quantity_mismatch", "fill_event_mismatch"})
        self.assertTrue(
            all(issue["order_id"] == str(order.id) for issue in report["order_issues"])
        )

    def test_overfilled_order_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        PaperOrder.objects.filter(pk=order.pk).update(quantity=Decimal("1"))

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["order_fill_mismatch"])
        codes = {issue["code"] for issue in report["order_issues"]}
        self.assertEqual(codes, {"overfilled", "filled_quantity_mismatch"})

    def test_missing_event_log_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        order.events.all().delete()

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["missing_event_log"])
        self.assertEqual(report["order_count"], 1)
        self.assertEqual(report["event_count"], 0)
        self.assertEqual(
            report["order_issues"],
            [
                {
                    "order_id": str(order.id),
                    "code": "missing_event_log",
                    "detail": "The order has no lifecycle events.",
                }
            ],
        )

    def test_sequence_gap_and_incomplete_lifecycle_are_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        order.events.filter(sequence=1).delete()

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["issues"], ["event_lifecycle_mismatch", "event_sequence_gap"]
        )
        codes = {issue["code"] for issue in report["order_issues"]}
        self.assertEqual(codes, {"lifecycle_incomplete", "event_sequence_gap"})

    def test_status_tamper_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        PaperOrder.objects.filter(pk=order.pk).update(
            status=PaperOrder.Status.CANCELLED
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["event_status_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["order_issues"]],
            ["last_event_status_mismatch"],
        )
        self.assertEqual(report["cancelled_orders"], 1)

    def test_fill_event_tamper_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        order.events.filter(event_type=PaperOrderEvent.EventType.FILLED).update(
            fill_quantity=Decimal("1")
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"], ["fill_event_mismatch"])
        self.assertEqual(
            [issue["code"] for issue in report["order_issues"]],
            ["fill_event_mismatch"],
        )

    def test_pending_order_with_injected_fill_is_reported(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        fill = PaperFill.objects.create(
            order=order,
            quantity=Decimal("0.5"),
            price=Decimal("90"),
            fee=Decimal("0.045"),
            filled_at=timezone.now(),
        )
        # Record the injected fill in the ledger too so only the order's status
        # and event log are wrong.
        apply_cash_movement(
            self.account,
            PaperLedgerEntry.EntryType.TRADE,
            Decimal("10000") - Decimal("45") - Decimal("0.045") - self.account.cash,
            fee=Decimal("0.045"),
            quantity=Decimal("0.5"),
            price=Decimal("90"),
            order=order,
            fill=fill,
        )

        report = self.reconcile()

        self.assertFalse(report["ok"])
        self.assertEqual(
            report["issues"], ["fill_event_mismatch", "order_fill_mismatch"]
        )
        codes = {issue["code"] for issue in report["order_issues"]}
        self.assertEqual(codes, {"pending_with_fills", "fill_event_mismatch"})

    def test_reconciliation_api_reports_issues_and_is_workspace_scoped(self):
        member = User.objects.create_user(email="recon-member@example.com")
        outsider = User.objects.create_user(email="recon-outsider@example.com")
        add_member(
            workspace=self.workspace, user=member, role=Membership.Role.MEMBER
        )
        url = reverse(
            "paper_trading:account-reconciliation",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
            },
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        client = APIClient()

        client.force_authenticate(user=member)
        response = client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["ok"])
        self.assertEqual(response.data["issues"], [])
        self.assertEqual(response.data["order_count"], 1)
        self.assertEqual(response.data["event_count"], 4)
        self.assertEqual(response.data["ledger_entry_count"], 1)
        self.assertEqual(response.data["ledger_issues"], [])
        self.assertEqual(response.data["open_orders"], 1)
        self.assertEqual(response.data["order_issues"], [])

        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=self.account.cash - Decimal("1")
        )
        tampered = client.get(url)
        self.assertEqual(tampered.status_code, status.HTTP_200_OK)
        self.assertFalse(tampered.data["ok"])
        self.assertEqual(tampered.data["issues"], ["cash_mismatch"])

        client.force_authenticate(user=outsider)
        hidden = client.get(url)
        self.assertEqual(hidden.status_code, status.HTTP_404_NOT_FOUND)


class OrderFailureRecoveryTests(PaperReconciliationBaseTests):
    def test_failed_placement_rolls_back_and_client_retry_succeeds(self):
        with patch(
            f"{SERVICES}.transition_order",
            side_effect=RuntimeError("simulated crash"),
        ):
            with self.assertRaises(RuntimeError):
                place_order(
                    account=self.account,
                    instrument=self.instrument,
                    side="buy",
                    quantity=Decimal("1"),
                    client_order_id="crash-order-1",
                )
        self.account.refresh_from_db()
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertEqual(PaperOrderEvent.objects.count(), 0)
        self.assertEqual(PaperFill.objects.count(), 0)
        self.assertEqual(self.account.cash, Decimal("10000"))

        retried = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            client_order_id="crash-order-1",
        )
        self.assertEqual(retried.status, PaperOrder.Status.FILLED)
        self.assertEqual(retried.fills.count(), 1)
        self.assertEqual(retried.events.count(), 5)
        self.account.refresh_from_db()
        cash_after_retry = self.account.cash
        self.assertEqual(cash_after_retry, Decimal("9899.9"))

        replay = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            client_order_id="crash-order-1",
        )
        self.assertEqual(replay.pk, retried.pk)
        self.assertEqual(PaperOrder.objects.count(), 1)
        self.assertEqual(replay.events.count(), 5)
        self.assertEqual(replay.fills.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, cash_after_retry)
        self.assertTrue(self.reconcile()["ok"])

    def test_failed_fill_rolls_back_and_worker_retry_fills_once(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        add_candle(self.instrument, 90, hour=1)

        with patch(
            f"{SERVICES}.transition_order",
            side_effect=RuntimeError("simulated worker crash"),
        ):
            with self.assertRaises(RuntimeError):
                process_pending_orders(account=self.account)

        order.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(order.fills.count(), 0)
        self.assertEqual(order.events.count(), 4)
        self.assertEqual(event_types(order)[-1], "acknowledged")
        self.assertEqual(self.account.cash, Decimal("10000"))
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.filled"
            ).exists()
        )

        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.count(), 1)
        self.assertEqual(order.events.count(), 5)
        self.assertEqual(self.account.cash, Decimal("10000") - Decimal("90.09"))

        # A repeated worker pass after restart is a no-op.
        self.assertEqual(process_pending_orders(account=self.account), 0)
        order.refresh_from_db()
        self.assertEqual(order.fills.count(), 1)
        self.assertEqual(order.events.count(), 5)
        self.assertTrue(self.reconcile()["ok"])

    def test_failed_cancel_rolls_back_and_retry_cancels_once(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        with patch(
            f"{SERVICES}.transition_order",
            side_effect=RuntimeError("simulated crash"),
        ):
            with self.assertRaises(RuntimeError):
                cancel_order(account=self.account, order=order, actor=self.user)

        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(order.events.count(), 4)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.cancelled"
            ).exists()
        )

        cancelled = cancel_order(account=self.account, order=order, actor=self.user)
        self.assertEqual(cancelled.status, PaperOrder.Status.CANCELLED)
        self.assertEqual(cancelled.events.count(), 5)
        self.assertEqual(event_types(cancelled)[-1], "cancelled")
        with self.assertRaises(ValidationError):
            cancel_order(account=self.account, order=cancelled, actor=self.user)
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.events.count(), 5)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.cancelled"
            ).count(),
            1,
        )
        self.assertTrue(self.reconcile()["ok"])

    def test_failed_expiry_rolls_back_and_retry_expires_once(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        PaperOrder.objects.filter(pk=order.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with patch(
            f"{SERVICES}.transition_order",
            side_effect=RuntimeError("simulated worker crash"),
        ):
            with self.assertRaises(RuntimeError):
                process_pending_orders(account=self.account)

        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(order.events.count(), 4)
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.expired"
            ).exists()
        )

        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.EXPIRED)
        self.assertEqual(order.events.count(), 5)
        self.assertEqual(event_types(order)[-1], "expired")
        self.assertEqual(process_pending_orders(account=self.account), 0)
        order.refresh_from_db()
        self.assertEqual(order.events.count(), 5)
        self.assertTrue(self.reconcile()["ok"])


class LegacyOrderBackfillTests(PaperReconciliationBaseTests):
    def _load_migration(self, filename, module_name):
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

    def _backfill(self):
        return self._load_migration(
            "0013_backfill_paper_order_events.py", "paper_order_event_backfill"
        ).backfill_order_events

    def _backfill_ledger(self):
        return self._load_migration(
            "0014_paperledgerentry.py", "paper_cash_ledger_backfill"
        ).backfill_cash_ledger

    def test_backfill_reconstructs_legacy_order_lifecycle(self):
        now = timezone.now()
        legacy_pending = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.LIMIT,
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            status=PaperOrder.Status.PENDING,
        )
        legacy_filled = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("2"),
            status=PaperOrder.Status.FILLED,
            filled_at=now,
        )
        PaperFill.objects.create(
            order=legacy_filled,
            quantity=Decimal("2"),
            price=Decimal("100"),
            fee=Decimal("0.2"),
            filled_at=now,
        )
        legacy_cancelled = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.LIMIT,
            quantity=Decimal("2"),
            limit_price=Decimal("100"),
            status=PaperOrder.Status.CANCELLED,
            filled_at=now,
        )
        PaperFill.objects.create(
            order=legacy_cancelled,
            quantity=Decimal("1"),
            price=Decimal("100"),
            fee=Decimal("0.1"),
            filled_at=now,
        )
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=Decimal("10000") - Decimal("200.2") - Decimal("100.1")
        )
        # Simulate a pre-0014 account that predates the cash ledger.
        PaperLedgerEntry.objects.filter(account=self.account).delete()

        before = self.reconcile()
        self.assertFalse(before["ok"])
        self.assertIn("missing_event_log", before["issues"])
        self.assertIn("missing_ledger", before["issues"])
        self.assertEqual(before["event_count"], 0)
        self.assertEqual(before["ledger_entry_count"], 0)
        self.assertEqual(len(before["order_issues"]), 3)

        backfill = self._backfill()
        backfill(django_apps, None)
        # Re-running the data migration must not add duplicate events.
        backfill(django_apps, None)
        ledger_backfill = self._backfill_ledger()
        ledger_backfill(django_apps, None)
        ledger_backfill(django_apps, None)

        after = self.reconcile()
        self.assertTrue(after["ok"])
        self.assertEqual(after["issues"], [])
        self.assertEqual(after["ledger_issues"], [])
        self.assertEqual(after["order_issues"], [])
        self.assertEqual(after["order_count"], 3)
        self.assertEqual(after["event_count"], 4 + 5 + 6)
        self.assertEqual(after["ledger_entry_count"], 3)

        self.assertEqual(
            event_types(legacy_pending),
            ["created", "validated", "submitted", "acknowledged"],
        )
        filled_events = list(legacy_filled.events.order_by("sequence"))
        self.assertEqual(
            [event.event_type for event in filled_events],
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        self.assertEqual([event.sequence for event in filled_events], [1, 2, 3, 4, 5])
        self.assertEqual(filled_events[-1].fill_quantity, Decimal("2"))
        self.assertEqual(filled_events[-1].price, Decimal("100"))
        self.assertEqual(filled_events[-1].fee, Decimal("0.2"))
        self.assertEqual(filled_events[-1].to_status, "filled")

        cancelled_events = list(legacy_cancelled.events.order_by("sequence"))
        self.assertEqual(
            [event.event_type for event in cancelled_events],
            [
                "created",
                "validated",
                "submitted",
                "acknowledged",
                "partially_filled",
                "cancelled",
            ],
        )
        self.assertEqual(cancelled_events[-2].fill_quantity, Decimal("1"))
        self.assertEqual(cancelled_events[-1].from_status, "partially_filled")
        self.assertEqual(cancelled_events[-1].to_status, "cancelled")

    def test_backfill_preserves_inconsistent_legacy_orders_as_issues(self):
        legacy = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("2"),
            status=PaperOrder.Status.FILLED,
            filled_at=timezone.now(),
        )
        PaperFill.objects.create(
            order=legacy,
            quantity=Decimal("1"),
            price=Decimal("100"),
            fee=Decimal("0.1"),
            filled_at=timezone.now(),
        )
        PaperAccount.objects.filter(pk=self.account.pk).update(
            cash=Decimal("10000") - Decimal("100.1")
        )
        PaperLedgerEntry.objects.filter(account=self.account).delete()

        self._backfill()(django_apps, None)
        self._backfill_ledger()(django_apps, None)

        report = self.reconcile()
        self.assertFalse(report["ok"])
        self.assertEqual(report["ledger_issues"], [])
        self.assertEqual(report["issues"], ["order_fill_mismatch"])
        codes = {issue["code"] for issue in report["order_issues"]}
        self.assertIn("filled_quantity_mismatch", codes)
        self.assertNotIn("missing_event_log", codes)
        self.assertEqual(report["event_count"], 6)
