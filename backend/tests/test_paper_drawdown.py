"""Drawdown monitoring, limits and safety suspension tests (M5 slice C)."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.models import (
    PaperAccount,
    PaperEquitySnapshot,
    PaperOrder,
    PaperRiskDecision,
)
from apps.paper_trading.services import (
    ACCOUNT_DAILY_LOSS_REASON,
    ACCOUNT_DRAWDOWN_REASON,
    account_drawdown,
    adjust_account_cash,
    clone_account,
    create_account,
    create_strategy_link,
    evaluate_paper_safety_pauses,
    place_order,
    process_new_candles,
    reset_account,
    set_account_trading_paused,
    update_account_risk_limits,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, AuditLog
from apps.workspaces.services import create_workspace
from tests.test_paper_oms import add_candle, make_instrument
from tests.test_paper_risk_and_reliability import START, SequenceRunner


def as_decimal(value):
    return Decimal(str(value))


class DrawdownBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="drawdown@example.com")
        self.workspace = create_workspace(name="Drawdown Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
            created_by=self.user,
        )

    def add_snapshot(self, equity, days_ago=1):
        return PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=timezone.now().date() - timedelta(days=days_ago),
            cash=Decimal(str(equity)),
            positions_value=Decimal("0"),
            equity=Decimal(str(equity)),
        )

    def set_limits(self, **limits):
        self.account = update_account_risk_limits(
            account=self.account, limits=limits, actor=self.user
        )
        return self.account


class AccountDrawdownTests(DrawdownBaseTests):
    def test_fresh_account_has_no_drawdown(self):
        result = account_drawdown(self.account)
        self.assertEqual(result["peak_equity"], Decimal("10000"))
        self.assertEqual(result["drawdown"], Decimal("0"))
        self.assertEqual(result["drawdown_pct"], Decimal("0"))
        self.assertFalse(result["limit_reached"])
        self.assertIsNone(result["max_drawdown_pct"])

    def test_snapshot_and_live_equity_set_peak_and_drawdown(self):
        self.add_snapshot(12000)
        result = account_drawdown(self.account)
        self.assertEqual(result["peak_equity"], Decimal("12000"))
        self.assertEqual(result["equity"], Decimal("10000"))
        self.assertEqual(result["drawdown_pct"], Decimal("16.6667"))

    def test_live_equity_raises_peak_and_tracks_the_drop(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("10"),
        )
        add_candle(self.instrument, 150, hour=1)
        peak = account_drawdown(self.account)
        self.assertEqual(peak["peak_equity"], Decimal("10500"))
        self.assertEqual(peak["drawdown_pct"], Decimal("0"))

        add_candle(self.instrument, 90, hour=2)
        result = account_drawdown(self.account)
        self.assertEqual(result["peak_equity"], Decimal("10500"))
        self.assertEqual(result["equity"], Decimal("9900"))
        self.assertEqual(result["drawdown_pct"], Decimal("5.7143"))
        self.assertFalse(result["limit_reached"])

    def test_cash_adjustments_do_not_change_peak_or_drawdown(self):
        self.add_snapshot(12000)
        before = account_drawdown(self.account)
        adjust_account_cash(
            account=self.account, amount=Decimal("2000"), reason="Deposit", actor=self.user
        )
        adjust_account_cash(
            account=self.account, amount=Decimal("-1000"), reason="Withdrawal", actor=self.user
        )
        after = account_drawdown(self.account)
        self.assertEqual(after["equity"], Decimal("11000"))
        self.assertEqual(after["adjusted_equity"], Decimal("10000"))
        self.assertEqual(after["peak_equity"], before["peak_equity"])
        self.assertEqual(after["drawdown_pct"], before["drawdown_pct"])
        self.assertEqual(after["drawdown_pct"], Decimal("16.6667"))

    def test_reset_clears_stored_peak_and_drawdown(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        self.assertTrue(account_drawdown(self.account)["limit_reached"])
        self.account.refresh_from_db()
        self.assertEqual(self.account.peak_equity, Decimal("12000"))

        reset_account(account=self.account, actor=self.user)
        self.account.refresh_from_db()
        self.assertEqual(self.account.peak_equity, Decimal("10000"))
        result = account_drawdown(self.account)
        self.assertEqual(result["peak_equity"], Decimal("10000"))
        self.assertEqual(result["drawdown_pct"], Decimal("0"))
        self.assertFalse(result["limit_reached"])

    def test_drawdown_limit_is_reached_at_the_threshold(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        self.assertTrue(account_drawdown(self.account)["limit_reached"])

        self.set_limits(max_drawdown_pct=Decimal("16.6668"))
        self.assertFalse(account_drawdown(self.account)["limit_reached"])

        self.set_limits(max_drawdown_pct=Decimal("16.6667"))
        self.assertTrue(account_drawdown(self.account)["limit_reached"])


class DrawdownRiskGateTests(DrawdownBaseTests):
    def test_drawdown_limit_blocks_new_risk_and_records_decision(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                created_by=self.user,
            )

        self.assertIn("drawdown", ctx.exception.message_dict)
        self.assertEqual(PaperOrder.objects.count(), 0)
        row = PaperRiskDecision.objects.get(account=self.account)
        self.assertEqual(row.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(
            row.reasons,
            [
                {
                    "scope": "account",
                    "code": "drawdown",
                    "message": (
                        "Drawdown limit reached. New risk is blocked until "
                        "the drawdown recovers."
                    ),
                }
            ],
        )
        self.assertEqual(
            as_decimal(row.context["account"]["peak_equity"]), Decimal("12000")
        )
        self.assertEqual(
            as_decimal(row.context["account"]["drawdown_pct"]), Decimal("16.6667")
        )
        self.assertTrue(row.context["account"]["drawdown_limit_reached"])
        self.assertEqual(
            as_decimal(row.context["account"]["limits"]["max_drawdown_pct"]),
            Decimal("10"),
        )

    def test_drawdown_limit_allows_reducing_order(self):
        self.set_limits(max_drawdown_pct=Decimal("5"))
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("20"),
        )
        add_candle(self.instrument, 150, hour=1)
        # A safety-pause evaluation runs when the new candle is processed and
        # records the high-water mark of 11000 before the price falls back.
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        add_candle(self.instrument, 100, hour=2)

        result = account_drawdown(self.account)
        self.assertEqual(result["peak_equity"], Decimal("11000"))
        self.assertEqual(result["equity"], Decimal("10000"))
        self.assertTrue(result["limit_reached"])

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        self.assertIn("drawdown", ctx.exception.message_dict)

        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("5"),
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)

    def test_no_drawdown_limit_allows_order(self):
        self.add_snapshot(12000)
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertFalse(account_drawdown(self.account)["limit_reached"])

    def test_allowed_decision_context_includes_drawdown_snapshot(self):
        self.set_limits(max_drawdown_pct=Decimal("25"))
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        row = PaperRiskDecision.objects.get(
            account=self.account, stage=PaperRiskDecision.Stage.PLACEMENT
        )
        self.assertEqual(row.outcome, PaperRiskDecision.Outcome.ALLOWED)
        self.assertEqual(
            as_decimal(row.context["account"]["limits"]["max_drawdown_pct"]),
            Decimal("25"),
        )
        self.assertEqual(as_decimal(row.context["account"]["peak_equity"]), Decimal("10000"))
        self.assertEqual(as_decimal(row.context["account"]["drawdown_pct"]), Decimal("0"))
        self.assertFalse(row.context["account"]["drawdown_limit_reached"])


class DrawdownSafetyPauseTests(DrawdownBaseTests):
    def test_drawdown_breach_auto_pauses_account(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))

        self.assertEqual(evaluate_paper_safety_pauses(), 1)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        self.assertEqual(self.account.auto_pause_reason, ACCOUNT_DRAWDOWN_REASON)
        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        self.assertIn(ACCOUNT_DRAWDOWN_REASON, alert.summary)
        self.assertEqual(alert.detail, ACCOUNT_DRAWDOWN_REASON)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action="paper_account.auto_paused",
                metadata__reason=ACCOUNT_DRAWDOWN_REASON,
            ).exists()
        )

        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        self.assertEqual(
            Alert.objects.filter(
                workspace=self.workspace,
                kind=Alert.Kind.SAFETY_PAUSE,
                source_type="paper_account",
                source_id=str(self.account.id),
            ).count(),
            1,
        )

    def test_drawdown_pause_resumes_when_limit_raised_or_cleared(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        self.assertEqual(evaluate_paper_safety_pauses(), 1)

        self.set_limits(max_drawdown_pct=Decimal("50"))
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)
        self.assertEqual(self.account.auto_pause_reason, "")
        alert = Alert.objects.get(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_account",
            source_id=str(self.account.id),
        )
        self.assertTrue(alert.is_resolved)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action="paper_account.auto_resumed",
                metadata__reason=ACCOUNT_DRAWDOWN_REASON,
            ).exists()
        )

        self.set_limits(max_drawdown_pct=Decimal("10"))
        self.assertEqual(evaluate_paper_safety_pauses(), 1)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        self.set_limits(max_drawdown_pct=None)
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)

    def test_drawdown_pause_switches_to_daily_loss_and_back(self):
        self.set_limits(
            daily_loss_limit=Decimal("300"),
            max_drawdown_pct=Decimal("10"),
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("50"),
        )
        add_candle(self.instrument, 80, hour=1)

        self.assertEqual(evaluate_paper_safety_pauses(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.auto_pause_reason, ACCOUNT_DAILY_LOSS_REASON)

        # Raising the daily loss limit leaves the drawdown breach in place.
        self.set_limits(daily_loss_limit=Decimal("5000"))
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        self.assertEqual(self.account.auto_pause_reason, ACCOUNT_DRAWDOWN_REASON)
        open_alerts = Alert.objects.filter(
            workspace=self.workspace,
            kind=Alert.Kind.SAFETY_PAUSE,
            source_type="paper_account",
            source_id=str(self.account.id),
            is_resolved=False,
        )
        self.assertEqual(open_alerts.count(), 1)
        self.assertIn(ACCOUNT_DRAWDOWN_REASON, open_alerts.first().summary)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_account.auto_paused"
            ).count(),
            2,
        )

        # Raising the drawdown limit clears the drawdown breach as well.
        self.set_limits(max_drawdown_pct=Decimal("50"))
        self.assertEqual(evaluate_paper_safety_pauses(), 0)
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)

    def test_drawdown_pause_suspends_strategy_links_until_resumed(self):
        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        version = add_strategy_version(
            strategy=strategy,
            code=(
                "def generate_signals(prices, parameters):\n"
                "    return [1] * len(prices)\n"
            ),
            parameters={"window": 3},
            created_by=self.user,
        )
        link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("2"),
            created_by=self.user,
        )
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        add_candle(self.instrument, 100, hour=1)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=1)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 0)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START)
        self.assertEqual(PaperOrder.objects.count(), 0)

        # Resume moves the link to the newest candle so the pause window is skipped.
        self.set_limits(max_drawdown_pct=Decimal("50"))
        add_candle(self.instrument, 100, hour=2)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=2)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 0)
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(PaperOrder.objects.count(), 0)

        add_candle(self.instrument, 100, hour=3)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(processed, 1)
        order = PaperOrder.objects.get(account=self.account)
        self.assertEqual(order.quantity, Decimal("2"))
        self.assertEqual(order.side, "buy")
        self.assertEqual(order.source_link_id, link.id)

    def test_manual_resume_clears_drawdown_pause(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        self.assertEqual(evaluate_paper_safety_pauses(), 1)
        set_account_trading_paused(account=self.account, paused=False, actor=self.user)
        self.account.refresh_from_db()
        self.assertFalse(self.account.auto_paused)
        self.assertFalse(self.account.trading_paused)
        # The breach still exists, so the next evaluation pauses it again.
        self.assertEqual(evaluate_paper_safety_pauses(), 1)
        self.account.refresh_from_db()
        self.assertTrue(self.account.auto_paused)


class DrawdownApiAndModelTests(DrawdownBaseTests):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "paper_trading:account-detail",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
            },
        )
        self.list_url = reverse(
            "paper_trading:account-list-create",
            kwargs={"workspace_id": self.workspace.id},
        )

    def test_account_detail_exposes_drawdown(self):
        self.add_snapshot(12000)
        self.set_limits(max_drawdown_pct=Decimal("10"))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(as_decimal(response.data["peak_equity"]), Decimal("12000"))
        self.assertEqual(response.data["drawdown_pct"], 16.6667)
        self.assertIs(response.data["drawdown_limit_reached"], True)
        self.assertEqual(as_decimal(response.data["max_drawdown_pct"]), Decimal("10"))

    def test_patch_drawdown_limit_and_validation(self):
        response = self.client.patch(self.url, {"max_drawdown_pct": "25"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(as_decimal(response.data["max_drawdown_pct"]), Decimal("25"))
        self.account.refresh_from_db()
        self.assertEqual(self.account.max_drawdown_pct, Decimal("25"))

        for bad in ("0", "-5", "101"):
            response = self.client.patch(
                self.url, {"max_drawdown_pct": bad}, format="json"
            )
            self.assertEqual(
                response.status_code,
                status.HTTP_400_BAD_REQUEST,
                msg=f"value {bad}",
            )
            self.assertIn("max_drawdown_pct", response.data)

        response = self.client.patch(self.url, {"max_drawdown_pct": "100"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(as_decimal(response.data["max_drawdown_pct"]), Decimal("100"))
        response = self.client.patch(self.url, {"max_drawdown_pct": None}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["max_drawdown_pct"])

    def test_create_and_clone_include_drawdown_limit(self):
        response = self.client.post(
            self.list_url,
            {"name": "Limited", "initial_cash": "5000", "max_drawdown_pct": "15"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(as_decimal(response.data["max_drawdown_pct"]), Decimal("15"))
        created = PaperAccount.objects.get(pk=response.data["id"])
        self.assertEqual(created.max_drawdown_pct, Decimal("15"))

        bad = self.client.post(
            self.list_url,
            {"name": "Bad", "max_drawdown_pct": "101"},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("max_drawdown_pct", bad.data)

        cloned = clone_account(account=created, actor=self.user)
        self.assertEqual(cloned.max_drawdown_pct, Decimal("15"))

    def test_model_validation_and_check_constraint(self):
        self.account.max_drawdown_pct = Decimal("0")
        with self.assertRaises(ValidationError) as ctx:
            self.account.full_clean()
        self.assertIn("max_drawdown_pct", ctx.exception.message_dict)

        self.account.max_drawdown_pct = Decimal("101")
        with self.assertRaises(ValidationError) as ctx:
            self.account.full_clean()
        self.assertIn("max_drawdown_pct", ctx.exception.message_dict)

        self.account.max_drawdown_pct = None
        for bad in (Decimal("0"), Decimal("-1"), Decimal("100.0001")):
            with self.assertRaises(IntegrityError), transaction.atomic():
                PaperAccount.objects.filter(pk=self.account.pk).update(
                    max_drawdown_pct=bad
                )
        PaperAccount.objects.filter(pk=self.account.pk).update(
            max_drawdown_pct=Decimal("100")
        )
        self.account.refresh_from_db()
        self.assertEqual(self.account.max_drawdown_pct, Decimal("100"))
