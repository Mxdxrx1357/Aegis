"""Execution anomaly detection tests (M5 slice D)."""

from datetime import datetime, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.models import (
    PaperExecutionAnomaly,
    PaperFill,
    PaperOrder,
    PaperOrderEvent,
    PaperStrategyLink,
)
from apps.paper_trading.services import (
    EXECUTION_ANOMALY_PAUSE_PREFIX,
    _money,
    create_account,
    create_strategy_link,
    evaluate_paper_execution_anomalies,
    evaluate_paper_safety_pauses,
    place_order,
    update_strategy_link,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, AuditLog
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import add_candle, make_instrument


def as_decimal(value):
    return Decimal(str(value))


class AnomalyBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="anomaly@example.com")
        self.workspace = create_workspace(name="Anomaly Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def buy(self, quantity="10", **extra):
        return place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal(quantity),
            **extra,
        )

    def make_link(self):
        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        version = add_strategy_version(
            strategy=strategy, code="x = 1\n", created_by=self.user
        )
        return create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("5"),
            created_by=self.user,
        )

    def anomalies(self, **filters):
        return PaperExecutionAnomaly.objects.filter(account=self.account, **filters)


class ExecutionAnomalyDetectionTests(AnomalyBaseTests):
    def test_clean_fills_raise_no_anomalies(self):
        order = self.buy()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(evaluate_paper_execution_anomalies(), 0)
        self.assertEqual(PaperExecutionAnomaly.objects.count(), 0)
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace, kind=Alert.Kind.EXECUTION_ANOMALY
            ).exists()
        )

    def test_fee_mismatch_is_recorded_once_alerted_and_audited(self):
        order = self.buy()
        fill = PaperFill.objects.get(order=order)
        PaperFill.objects.filter(pk=fill.pk).update(fee=Decimal("5"))

        self.assertEqual(evaluate_paper_execution_anomalies(), 1)
        anomaly = PaperExecutionAnomaly.objects.get(code="fee_mismatch")
        self.assertEqual(anomaly.account_id, self.account.id)
        self.assertEqual(anomaly.order_id, order.id)
        self.assertEqual(anomaly.fill_id, fill.id)
        self.assertEqual(anomaly.source_link_id, None)
        self.assertEqual(as_decimal(anomaly.context["fee"]), Decimal("5"))
        self.assertEqual(as_decimal(anomaly.context["expected_fee"]), Decimal("1"))
        self.assertIn("fee", anomaly.detail.lower())

        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.EXECUTION_ANOMALY,
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        self.assertFalse(alert.is_resolved)
        self.assertEqual(alert.severity, Alert.Severity.CRITICAL)
        self.assertIn("fee_mismatch", alert.summary)
        self.assertIn("fee_mismatch", alert.detail)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action="paper_account.execution_anomaly",
                target_type="paper_account",
                target_id=str(self.account.id),
            ).exists()
        )

        # Re-scanning the same tampered fill records nothing new.
        self.assertEqual(evaluate_paper_execution_anomalies(), 0)
        self.assertEqual(self.anomalies().count(), 1)

        # A second tampered fill adds a row and refreshes the same open alert.
        second = self.buy()
        PaperFill.objects.filter(order=second).update(fee=Decimal("7"))
        self.assertEqual(evaluate_paper_execution_anomalies(), 1)
        self.assertEqual(self.anomalies(code="fee_mismatch").count(), 2)
        self.assertEqual(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.EXECUTION_ANOMALY,
                source_type="paper_account",
                source_id=str(self.account.id),
                is_resolved=False,
            ).count(),
            1,
        )

    def test_future_dated_fill_is_detected(self):
        order = self.buy()
        now = timezone.now()
        PaperFill.objects.filter(order=order).update(
            filled_at=now + timedelta(hours=1)
        )
        self.assertEqual(evaluate_paper_execution_anomalies(now=now), 2)
        codes = set(self.anomalies().values_list("code", flat=True))
        self.assertEqual(codes, {"fill_in_future", "fill_after_close"})

    def test_fill_before_order_is_detected(self):
        order = self.buy()
        PaperFill.objects.filter(order=order).update(
            filled_at=order.created_at - timedelta(minutes=5)
        )
        self.assertEqual(evaluate_paper_execution_anomalies(), 1)
        anomaly = self.anomalies().get()
        self.assertEqual(anomaly.code, "fill_before_order")

    def test_fill_after_order_close_is_detected(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("10"),
            order_type=PaperOrder.OrderType.LIMIT,
            limit_price=Decimal("90"),
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        from apps.paper_trading.services import cancel_order

        cancel_order(account=self.account, order=order)
        closed = PaperOrderEvent.objects.get(
            order=order, event_type=PaperOrderEvent.EventType.CANCELLED
        )
        filled_at = closed.created_at + timedelta(seconds=10)
        PaperFill.objects.create(
            order=order,
            quantity=Decimal("1"),
            price=Decimal("90"),
            fee=_money(Decimal("1") * Decimal("90") * Decimal("0.001")),
            filled_at=filled_at,
        )
        closed.refresh_from_db()
        cutoff = filled_at + timedelta(seconds=10)
        self.assertEqual(evaluate_paper_execution_anomalies(now=cutoff), 1)
        anomaly = self.anomalies().get()
        self.assertEqual(anomaly.code, "fill_after_close")
        self.assertLess(
            abs(datetime.fromisoformat(anomaly.context["closed_at"]) - closed.created_at),
            timedelta(seconds=1),
        )

    def test_limit_price_mismatch_is_detected(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("10"),
            order_type=PaperOrder.OrderType.LIMIT,
            limit_price=Decimal("105"),
        )
        fill = PaperFill.objects.get(order=order)
        self.assertEqual(fill.price, Decimal("105"))
        PaperFill.objects.filter(pk=fill.pk).update(price=Decimal("106"))

        self.assertEqual(evaluate_paper_execution_anomalies(), 2)
        anomaly = self.anomalies(code="limit_price_mismatch").get()
        self.assertEqual(as_decimal(anomaly.context["fill_price"]), Decimal("106"))
        self.assertEqual(as_decimal(anomaly.context["limit_price"]), Decimal("105"))
        self.assertTrue(self.anomalies(code="fee_mismatch").exists())

    def test_overfill_is_recorded_once_per_order(self):
        order = self.buy()
        filled_at = timezone.now() + timedelta(seconds=30)
        PaperFill.objects.create(
            order=order,
            quantity=Decimal("1"),
            price=Decimal("100"),
            fee=_money(Decimal("1") * Decimal("100") * Decimal("0.001")),
            filled_at=filled_at,
        )
        cutoff = filled_at + timedelta(seconds=10)
        self.assertEqual(evaluate_paper_execution_anomalies(now=cutoff), 2)
        anomaly = self.anomalies(code="overfill").get()
        self.assertIsNone(anomaly.fill_id)
        self.assertEqual(anomaly.order_id, order.id)
        self.assertEqual(as_decimal(anomaly.context["filled_quantity"]), Decimal("11"))
        self.assertEqual(as_decimal(anomaly.context["order_quantity"]), Decimal("10"))
        self.assertEqual(
            self.anomalies(code="fill_after_close").count(), 1
        )

        self.assertEqual(evaluate_paper_execution_anomalies(now=cutoff), 0)
        self.assertEqual(self.anomalies(code="overfill").count(), 1)

    def test_incomplete_fill_is_detected(self):
        order = self.buy()
        PaperFill.objects.filter(order=order).update(quantity=Decimal("5"))
        self.assertEqual(evaluate_paper_execution_anomalies(), 2)
        anomaly = self.anomalies(code="incomplete_fill").get()
        self.assertIsNone(anomaly.fill_id)
        self.assertEqual(anomaly.order_id, order.id)
        self.assertEqual(as_decimal(anomaly.context["filled_quantity"]), Decimal("5"))
        self.assertEqual(as_decimal(anomaly.context["order_quantity"]), Decimal("10"))
        self.assertTrue(self.anomalies(code="fee_mismatch").exists())
        self.assertFalse(self.anomalies(code="overfill").exists())

    def test_partial_fills_within_quantity_are_clean(self):
        order = self.buy()
        PaperFill.objects.filter(order=order).delete()
        PaperFill.objects.create(
            order=order,
            quantity=Decimal("4"),
            price=Decimal("100"),
            fee=_money(Decimal("4") * Decimal("100") * Decimal("0.001")),
            filled_at=order.created_at,
        )
        # Duplicate fee/price rows for the same order would trip the unique
        # constraint per fill only when a fill already has that anomaly.
        PaperOrder.objects.filter(pk=order.pk).update(
            status=PaperOrder.Status.PARTIALLY_FILLED
        )
        self.assertEqual(evaluate_paper_execution_anomalies(), 0)

    def test_future_fill_outside_created_order_window_is_still_scanned(self):
        order = self.buy()
        far_future = timezone.now() + timedelta(days=3)
        PaperFill.objects.filter(order=order).update(filled_at=far_future)
        self.assertEqual(evaluate_paper_execution_anomalies(now=timezone.now()), 2)
        self.assertTrue(self.anomalies(code="fill_in_future").exists())

    def test_link_order_anomaly_pauses_link_for_manual_resume(self):
        link = self.make_link()
        order = self.buy(quantity="2", source_link=link)
        fill = PaperFill.objects.get(order=order)
        PaperFill.objects.filter(pk=fill.pk).update(fee=Decimal("9"))

        self.assertEqual(evaluate_paper_execution_anomalies(), 1)
        anomaly = self.anomalies().get()
        self.assertEqual(anomaly.source_link_id, link.id)
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        expected_prefix = f"{EXECUTION_ANOMALY_PAUSE_PREFIX}fee_mismatch"
        self.assertEqual(link.auto_pause_reason, expected_prefix)
        self.assertEqual(link.last_error, expected_prefix)
        self.assertTrue(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.SAFETY_PAUSE,
                source_type="paper_strategy_link",
                source_id=str(link.id),
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action="paper_strategy_link.auto_paused",
                metadata__reason=expected_prefix,
            ).exists()
        )

        # The anomaly pause is manual-resume only.
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        link.refresh_from_db()
        self.assertTrue(link.auto_paused)
        self.assertEqual(link.auto_pause_reason, expected_prefix)

        resumed = update_strategy_link(link=link, is_active=True)
        self.assertFalse(resumed.auto_paused)
        self.assertEqual(resumed.auto_pause_reason, "")

    def test_anomaly_is_append_only_and_code_constrained(self):
        order = self.buy()
        PaperFill.objects.filter(order=order).update(fee=Decimal("5"))
        evaluate_paper_execution_anomalies()
        anomaly = self.anomalies().get()
        anomaly.detail = "changed"
        with self.assertRaises(ValueError):
            anomaly.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperExecutionAnomaly.objects.create(
                account=self.account, order=order, code="not_a_code"
            )

    def test_task_runs_the_scan(self):
        from apps.paper_trading.tasks import evaluate_paper_execution_anomalies as task

        order = self.buy()
        PaperFill.objects.filter(order=order).update(fee=Decimal("5"))
        self.assertEqual(task(), 1)
        self.assertEqual(PaperExecutionAnomaly.objects.count(), 1)


class ExecutionAnomalyApiTests(AnomalyBaseTests):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "paper_trading:execution-anomalies",
            kwargs={"workspace_id": self.workspace.id},
        )

    def test_list_filters_and_validation(self):
        first = self.buy()
        PaperFill.objects.filter(order=first).update(fee=Decimal("5"))
        second = self.buy()
        PaperFill.objects.filter(order=second).update(filled_at=timezone.now() + timedelta(hours=1))
        evaluate_paper_execution_anomalies()

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 3)
        self.assertEqual(
            {row["code"] for row in response.data},
            {"fee_mismatch", "fill_in_future", "fill_after_close"},
        )

        filtered = self.client.get(self.url, {"code": "fee_mismatch"})
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(len(filtered.data), 1)
        self.assertEqual(filtered.data[0]["account_id"], str(self.account.id))
        self.assertEqual(filtered.data[0]["fill_id"], str(PaperFill.objects.get(order=first).id))

        by_account = self.client.get(self.url, {"account_id": str(self.account.id)})
        self.assertEqual(by_account.status_code, status.HTTP_200_OK)
        self.assertEqual(len(by_account.data), 3)

        limited = self.client.get(self.url, {"limit": "1"})
        self.assertEqual(len(limited.data), 1)

        for params in (
            {"code": "not_a_code"},
            {"account_id": "not-a-uuid"},
            {"link_id": "not-a-uuid"},
            {"limit": "abc"},
        ):
            bad = self.client.get(self.url, params)
            self.assertEqual(
                bad.status_code, status.HTTP_400_BAD_REQUEST, msg=str(params)
            )

        outsider = User.objects.create_user(email="outsider@example.com")
        self.client.force_authenticate(user=outsider)
        hidden = self.client.get(self.url)
        self.assertEqual(hidden.status_code, status.HTTP_404_NOT_FOUND)
