"""Risk-decision audit trail tests for paper orders (M5 slice B)."""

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
    PaperFill,
    PaperLedgerEntry,
    PaperOrder,
    PaperRiskDecision,
)
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    place_order,
    process_new_candles,
    process_pending_orders,
    update_account_risk_limits,
    update_strategy_link,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    update_portfolio_limits,
)
from tests.test_paper_oms import add_candle, make_instrument
from tests.test_paper_risk_and_reliability import START, SequenceRunner


def as_decimal(value):
    return Decimal(str(value))


class PaperRiskDecisionBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="risk-log@example.com")
        self.workspace = create_workspace(name="Risk Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100, hour=0)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
            created_by=self.user,
        )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={"window": 3},
            created_by=self.user,
        )

    def make_link(self, **overrides):
        options = {
            "account": self.account,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "quantity": Decimal("2"),
            "created_by": self.user,
        }
        options.update(overrides)
        return create_strategy_link(**options)

    def decisions(self, account=None):
        account = account or self.account
        return list(
            PaperRiskDecision.objects.filter(account=account).order_by(
                "created_at", "id"
            )
        )


class RiskDecisionRecordingTests(PaperRiskDecisionBaseTests):
    def test_allowed_market_order_records_placement_and_fill_decisions(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
            created_by=self.user,
        )

        placement = PaperRiskDecision.objects.get(
            account=self.account, stage=PaperRiskDecision.Stage.PLACEMENT
        )
        self.assertEqual(placement.outcome, PaperRiskDecision.Outcome.ALLOWED)
        self.assertEqual(placement.side, "buy")
        self.assertEqual(placement.order_type, "market")
        self.assertEqual(placement.quantity, Decimal("2"))
        self.assertEqual(placement.price, Decimal("100"))
        self.assertIsNone(placement.order_id)
        self.assertEqual(placement.instrument_id, self.instrument.id)
        self.assertEqual(placement.created_by_id, self.user.id)
        self.assertEqual(placement.reasons, [])
        self.assertIsNone(placement.context["account"]["limits"]["max_order_value"])
        self.assertEqual(
            as_decimal(placement.context["account"]["current_quantity"]),
            Decimal("0"),
        )
        self.assertEqual(
            placement.context["account"]["daily_loss_reached"], False
        )
        self.assertNotIn("strategy_link", placement.context)
        self.assertNotIn("portfolio", placement.context)

        fill = PaperRiskDecision.objects.get(
            account=self.account, stage=PaperRiskDecision.Stage.FILL
        )
        self.assertEqual(fill.outcome, PaperRiskDecision.Outcome.ALLOWED)
        self.assertEqual(fill.order_id, order.id)
        self.assertEqual(fill.reasons, [])
        self.assertEqual(fill.context["account"]["limits"], placement.context["account"]["limits"])
        self.assertEqual(len(self.decisions()), 2)
        self.assertEqual(
            PaperLedgerEntry.objects.filter(account=self.account).count(), 2
        )

    def test_blocked_account_limit_records_reason_and_context(self):
        update_account_risk_limits(
            account=self.account, limits={"max_order_value": Decimal("500")}
        )

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("6"),
                created_by=self.user,
            )

        self.assertIn("order_value", ctx.exception.message_dict)
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertEqual(PaperFill.objects.count(), 0)
        rows = self.decisions()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.stage, PaperRiskDecision.Stage.PLACEMENT)
        self.assertEqual(row.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertIsNone(row.order_id)
        self.assertEqual(row.created_by_id, self.user.id)
        self.assertEqual(
            row.reasons,
            [
                {
                    "scope": "account",
                    "code": "order_value",
                    "message": "Order value exceeds the account maximum order value.",
                }
            ],
        )
        self.assertEqual(
            as_decimal(row.context["account"]["limits"]["max_order_value"]),
            Decimal("500"),
        )

    def test_strategy_link_limit_block_records_link_scope(self):
        link = self.make_link(max_order_value=Decimal("150"))

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("2"),
                source_link=link,
                source_candle_at=START,
                created_by=self.user,
            )

        self.assertIn("order_value", ctx.exception.message_dict)
        row = self.decisions()[0]
        self.assertEqual(row.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(row.source_link_id, link.id)
        self.assertIn("strategy_link", row.context)
        self.assertEqual(row.reasons[0]["scope"], "strategy_link")
        self.assertEqual(row.reasons[0]["code"], "order_value")
        self.assertEqual(
            as_decimal(row.context["strategy_link"]["limits"]["max_order_value"]),
            Decimal("150"),
        )

    def test_strategy_runtime_order_blocked_by_account_limit_is_recorded(self):
        link = self.make_link(quantity=Decimal("2"))
        update_account_risk_limits(
            account=self.account, limits={"max_order_value": Decimal("50")}
        )
        add_candle(self.instrument, 100, hour=1)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=1)],
            runner=SequenceRunner([1]),
        )

        self.assertEqual(processed, 1)
        self.assertEqual(PaperOrder.objects.count(), 0)
        link.refresh_from_db()
        self.assertIn("maximum order value", link.last_error)
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_strategy_link",
            source_id=str(link.id),
        )
        self.assertEqual(alert.kind, Alert.Kind.RISK_LIMIT)
        self.assertFalse(alert.is_resolved)
        rows = self.decisions()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.stage, PaperRiskDecision.Stage.PLACEMENT)
        self.assertEqual(row.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(row.source_link_id, link.id)
        self.assertIsNone(row.created_by_id)
        self.assertEqual(row.reasons[0]["scope"], "account")
        self.assertEqual(row.reasons[0]["code"], "order_value")

    def test_portfolio_limit_block_records_exposure_snapshot(self):
        other = create_account(
            workspace=self.workspace,
            name="Second",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0"),
        )
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_gross_exposure": Decimal("1000")},
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("8"),
        )

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=other,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("3"),
                created_by=self.user,
            )

        self.assertIn("portfolio_gross", ctx.exception.message_dict)
        row = PaperRiskDecision.objects.get(account=other, outcome="blocked")
        self.assertEqual(row.stage, PaperRiskDecision.Stage.PLACEMENT)
        self.assertEqual(
            row.reasons,
            [
                {
                    "scope": "portfolio",
                    "code": "portfolio_gross",
                    "message": "Order would exceed the workspace gross exposure limit.",
                }
            ],
        )
        self.assertEqual(
            as_decimal(row.context["portfolio"]["gross"]), Decimal("1100")
        )
        self.assertEqual(
            as_decimal(row.context["portfolio"]["limits"]["max_gross_exposure"]),
            Decimal("1000"),
        )
        self.assertNotIn("strategy_link", row.context)

    def test_pending_link_order_rechecks_link_limit_and_records_blocked_fill(self):
        link = self.make_link(
            quantity=Decimal("4"), max_order_value=Decimal("500")
        )
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("4"),
            limit_price=Decimal("90"),
            source_link=link,
            source_candle_at=START,
            created_by=self.user,
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(
            PaperRiskDecision.objects.filter(
                account=self.account,
                stage=PaperRiskDecision.Stage.PLACEMENT,
                outcome=PaperRiskDecision.Outcome.ALLOWED,
                order__isnull=True,
            ).count(),
            1,
        )
        self.assertEqual(
            PaperRiskDecision.objects.filter(
                account=self.account, outcome=PaperRiskDecision.Outcome.BLOCKED
            ).count(),
            0,
        )

        # The link limit drops after the order was placed; the fill re-checks it.
        update_strategy_link(
            link=link, max_order_value=Decimal("300"), actor=self.user
        )
        add_candle(self.instrument, 85, hour=1)

        self.assertEqual(process_pending_orders(account=self.account), 1)

        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.REJECTED)
        self.assertIn(
            "strategy link maximum order value",
            order.events.order_by("-sequence").first().reason,
        )
        self.assertEqual(PaperFill.objects.count(), 0)
        fill_row = PaperRiskDecision.objects.get(
            account=self.account, stage=PaperRiskDecision.Stage.FILL
        )
        self.assertEqual(fill_row.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(fill_row.order_id, order.id)
        self.assertEqual(fill_row.source_link_id, link.id)
        self.assertEqual(fill_row.quantity, Decimal("4"))
        self.assertEqual(fill_row.price, Decimal("90"))
        self.assertEqual(fill_row.reasons[0]["scope"], "strategy_link")
        self.assertEqual(fill_row.reasons[0]["code"], "order_value")
        self.assertEqual(fill_row.created_by_id, self.user.id)
        alert = Alert.objects.get(
            workspace=self.workspace,
            source_type="paper_order",
            source_id=str(order.id),
        )
        self.assertEqual(alert.kind, Alert.Kind.RISK_LIMIT)

    def test_pending_link_order_fills_when_limit_still_allows_it(self):
        link = self.make_link(
            quantity=Decimal("4"), max_order_value=Decimal("500")
        )
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("4"),
            limit_price=Decimal("90"),
            source_link=link,
            source_candle_at=START,
        )
        add_candle(self.instrument, 85, hour=1)

        self.assertEqual(process_pending_orders(account=self.account), 1)

        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(PaperFill.objects.count(), 1)
        fill_row = PaperRiskDecision.objects.get(
            account=self.account, stage=PaperRiskDecision.Stage.FILL
        )
        self.assertEqual(fill_row.outcome, PaperRiskDecision.Outcome.ALLOWED)
        self.assertEqual(fill_row.order_id, order.id)
        self.assertEqual(fill_row.source_link_id, link.id)
        self.assertEqual(
            PaperRiskDecision.objects.filter(
                account=self.account, outcome=PaperRiskDecision.Outcome.BLOCKED
            ).count(),
            0,
        )

    def test_failed_fill_after_allowed_check_leaves_no_fill_decision(self):
        poor = create_account(
            workspace=self.workspace,
            name="Small",
            initial_cash=Decimal("50"),
            fee_rate=Decimal("0"),
        )

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=poor,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=Decimal("1"),
                limit_price=Decimal("100"),
            )

        self.assertIn("quantity", ctx.exception.message_dict)
        order = PaperOrder.objects.get(account=poor)
        self.assertEqual(order.status, PaperOrder.Status.REJECTED)
        rows = self.decisions(poor)
        self.assertEqual(
            [(row.stage, row.outcome) for row in rows],
            [(PaperRiskDecision.Stage.PLACEMENT, PaperRiskDecision.Outcome.ALLOWED)],
        )

    def test_decisions_are_append_only_and_constrained(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        row = PaperRiskDecision.objects.filter(
            account=self.account, stage=PaperRiskDecision.Stage.PLACEMENT
        ).first()
        row.outcome = PaperRiskDecision.Outcome.BLOCKED
        with self.assertRaises(ValueError):
            row.save()

        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperRiskDecision.objects.create(
                account=self.account, stage="teleported", outcome="allowed"
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperRiskDecision.objects.create(
                account=self.account, stage="placement", outcome="maybe"
            )
        self.assertEqual(len(self.decisions()), 2)


class RiskDecisionApiTests(PaperRiskDecisionBaseTests):
    def setUp(self):
        super().setUp()
        self.viewer = User.objects.create_user(email="risk-viewer@example.com")
        self.outsider = User.objects.create_user(email="risk-outsider@example.com")
        add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.other_owner = User.objects.create_user(email="risk-other@example.com")
        self.other_workspace = create_workspace(
            name="Other Risk Desk", owner=self.other_owner
        )
        self.other_account = create_account(
            workspace=self.other_workspace,
            name="Elsewhere",
            initial_cash=Decimal("5000"),
            fee_rate=Decimal("0"),
        )
        place_order(
            account=self.other_account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.client = APIClient()
        self.url = reverse(
            "paper_trading:risk-decisions",
            kwargs={"workspace_id": self.workspace.id},
        )

        self.link = self.make_link(max_order_value=Decimal("150"))
        first = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        allowed = PaperRiskDecision.objects.filter(
            account=self.account, outcome="allowed"
        )
        allowed.filter(stage="placement").update(
            created_at=timezone.now() - timedelta(minutes=6)
        )
        allowed.filter(stage="fill").update(
            created_at=timezone.now() - timedelta(minutes=5)
        )
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("2"),
                source_link=self.link,
                source_candle_at=START,
                created_by=self.user,
            )
        self.first_order = first

    def test_lists_workspace_decisions_newest_first_for_viewers(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 3)
        self.assertEqual(
            [(row["stage"], row["outcome"]) for row in response.data],
            [
                ("placement", "blocked"),
                ("fill", "allowed"),
                ("placement", "allowed"),
            ],
        )
        blocked = response.data[0]
        self.assertEqual(blocked["account_id"], str(self.account.id))
        self.assertEqual(blocked["source_link_id"], str(self.link.id))
        self.assertIsNone(blocked["order_id"])
        self.assertEqual(blocked["reasons"][0]["scope"], "strategy_link")
        self.assertEqual(blocked["reasons"][0]["code"], "order_value")
        self.assertEqual(blocked["created_by_id"], str(self.user.id))
        self.assertNotIn("portfolio", blocked["context"])
        fill = response.data[1]
        self.assertEqual(fill["order_id"], str(self.first_order.id))
        self.assertEqual(fill["side"], "buy")
        self.assertEqual(fill["order_type"], "market")
        self.assertEqual(fill["quantity"], "1.000000000000")
        self.assertEqual(fill["price"], "100.0000000000")
        self.assertEqual(fill["reasons"], [])
        self.assertTrue(fill["context"]["account"]["limits"])

    def test_filters_account_link_outcome_stage_and_limit(self):
        self.client.force_authenticate(user=self.user)

        blocked = self.client.get(self.url, {"outcome": "blocked"})
        self.assertEqual(blocked.status_code, status.HTTP_200_OK)
        self.assertEqual(len(blocked.data), 1)
        self.assertEqual(blocked.data[0]["outcome"], "blocked")

        placement = self.client.get(self.url, {"stage": "placement"})
        self.assertEqual(len(placement.data), 2)
        self.assertTrue(all(row["stage"] == "placement" for row in placement.data))

        by_link = self.client.get(self.url, {"link_id": str(self.link.id)})
        self.assertEqual(len(by_link.data), 1)
        self.assertEqual(by_link.data[0]["source_link_id"], str(self.link.id))

        by_account = self.client.get(
            self.url, {"account_id": str(self.account.id), "limit": "1"}
        )
        self.assertEqual(len(by_account.data), 1)
        self.assertEqual(by_account.data[0]["outcome"], "blocked")

        clamped = self.client.get(self.url, {"limit": "0"})
        self.assertEqual(len(clamped.data), 1)
        default_limit = self.client.get(self.url, {"limit": ""})
        self.assertEqual(len(default_limit.data), 3)

    def test_rejects_bad_query_parameters(self):
        self.client.force_authenticate(user=self.user)
        for params in (
            {"account_id": "not-a-uuid"},
            {"link_id": "not-a-uuid"},
            {"outcome": "maybe"},
            {"stage": "teleported"},
            {"limit": "lots"},
        ):
            response = self.client.get(self.url, params)
            self.assertEqual(
                response.status_code,
                status.HTTP_400_BAD_REQUEST,
                msg=f"params {params}",
            )

    def test_workspace_scoping_and_authentication(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)

        other_url = reverse(
            "paper_trading:risk-decisions",
            kwargs={"workspace_id": self.other_workspace.id},
        )
        self.client.force_authenticate(user=self.user)
        self.assertEqual(self.client.get(other_url).status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.other_owner)
        response = self.client.get(other_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        self.assertTrue(
            all(row["account_id"] == str(self.other_account.id) for row in response.data)
        )
        foreign_account = self.client.get(
            other_url, {"account_id": str(self.account.id)}
        )
        self.assertEqual(foreign_account.status_code, status.HTTP_200_OK)
        self.assertEqual(foreign_account.data, [])

        anonymous = APIClient()
        self.assertEqual(anonymous.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
