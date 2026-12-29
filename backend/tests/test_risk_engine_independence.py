"""Proof tests for the independent paper order risk gate (P1-A).

The risk gate in ``apps.paper_trading.risk_engine`` must not depend on the
paper-trading service layer, the OMS, strategies, backtesting or broker code.
Account metrics (held quantity, daily loss, drawdown) arrive through an
injected adapter. These tests check the import boundary statically, exercise
the gate with plain stub metrics that never touch services, and prove the
service layer's historical wrappers still pass the live (patchable) metrics
through.
"""

import ast
import uuid
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading import risk_engine
from apps.paper_trading import services as paper_services
from apps.paper_trading.models import PaperOrder, PaperRiskDecision
from apps.workspaces.services import create_workspace

RISK_ENGINE_PATH = (
    Path(__file__).resolve().parents[1] / "apps" / "paper_trading" / "risk_engine.py"
)
PACKAGE = "apps.paper_trading"
FORBIDDEN_MODULES = (
    "apps.paper_trading.services",
    "apps.paper_trading.oms",
    "apps.paper_trading.ledger",
    "apps.strategies",
    "apps.backtesting",
    "apps.brokers",
    "apps.analytics",
    "apps.workspaces.services",
)
METRICS_FUNCTIONS = (
    "account_risk_evaluation",
    "link_risk_evaluation",
    "portfolio_limit_evaluation",
    "evaluate_order_risk",
    "enforce_order_risk",
    "enforce_fill_risk",
)


def _imported_modules(tree: ast.AST) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = PACKAGE.split(".")[: len(PACKAGE.split(".")) - (node.level - 1)]
                if node.module:
                    parts = parts + node.module.split(".")
                modules.add(".".join(parts))
            elif node.module:
                modules.add(node.module)
    return modules


class RiskEngineIndependenceTests(SimpleTestCase):
    """The gate module must stay free of service, OMS and strategy imports."""

    def setUp(self):
        self.source = RISK_ENGINE_PATH.read_text(encoding="utf-8")
        self.tree = ast.parse(self.source)

    def test_module_imports_no_service_oms_or_strategy_code(self):
        imported = _imported_modules(self.tree)
        offending = sorted(
            name
            for name in imported
            if any(
                name == forbidden or name.startswith(forbidden + ".")
                for forbidden in FORBIDDEN_MODULES
            )
        )
        self.assertEqual(offending, [], f"forbidden imports in risk_engine: {offending}")

    def test_module_does_not_reference_service_metrics_or_helpers(self):
        for name in ("RISK_METRICS", "held_quantity", "_daily_loss", "account_drawdown"):
            # The docstrings explain what is injected; code must not name them.
            self.assertNotIn(f" {name}(", self.source.lstrip(), name)
            self.assertNotIn(f"services.{name}", self.source)

    def test_every_metrics_consumer_takes_an_injected_metrics_argument(self):
        functions = {
            node.name: node
            for node in self.tree.body
            if isinstance(node, ast.FunctionDef)
        }
        for name in METRICS_FUNCTIONS:
            self.assertIn(name, functions)
            arguments = [arg.arg for arg in functions[name].args.args]
            arguments += [arg.arg for arg in functions[name].args.kwonlyargs]
            self.assertIn("metrics", arguments, name)

    def test_services_keeps_historical_aliases_and_wrappers(self):
        self.assertIs(paper_services.RiskBlocked, risk_engine.RiskBlocked)
        self.assertIs(
            paper_services._workspace_exposure_inputs,
            risk_engine.workspace_exposure_inputs,
        )
        self.assertIs(paper_services._exposure_totals, risk_engine.exposure_totals)
        self.assertIs(paper_services._record_blocked_fill, risk_engine.record_blocked_fill)
        for name in ("_evaluate_order_risk", "_enforce_order_risk", "_enforce_fill_risk"):
            wrapper = getattr(paper_services, name)
            self.assertTrue(callable(wrapper), name)
            self.assertIsNot(wrapper, getattr(risk_engine, name.lstrip("_"), None))


class StubMetrics:
    """Plain metrics adapter: no services, no database queries."""

    def __init__(self, *, quantity=Decimal("0"), daily_loss=Decimal("0"), drawdown=None):
        self.quantity = quantity
        self.loss = daily_loss
        self.drawdown_snapshot = drawdown or {
            "peak_equity": Decimal("10000"),
            "drawdown_pct": Decimal("0"),
            "limit_reached": False,
        }
        self.calls: list[str] = []

    def current_quantity(self, account, instrument):
        self.calls.append("current_quantity")
        return self.quantity

    def daily_loss(self, account):
        self.calls.append("daily_loss")
        return self.loss

    def drawdown(self, account):
        self.calls.append("drawdown")
        return self.drawdown_snapshot


def stub_account(**overrides):
    values = dict(
        max_order_value=Decimal("1000"),
        max_position_value=Decimal("5000"),
        daily_loss_limit=Decimal("500"),
        max_drawdown_pct=Decimal("0.2"),
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class RiskEngineMetricUnitTests(SimpleTestCase):
    """Pure evaluation logic driven only by stub metrics."""

    def test_account_evaluation_uses_injected_metrics(self):
        metrics = StubMetrics(
            quantity=Decimal("2"),
            drawdown={
                "peak_equity": Decimal("12000"),
                "drawdown_pct": Decimal("0.10"),
                "limit_reached": False,
            },
        )
        errors, context = risk_engine.account_risk_evaluation(
            stub_account(),
            SimpleNamespace(id="inst"),
            "buy",
            Decimal("1"),
            Decimal("100"),
            metrics=metrics,
        )
        self.assertEqual(errors, {})
        self.assertEqual(context["current_quantity"], Decimal("2"))
        self.assertEqual(context["peak_equity"], Decimal("12000"))
        self.assertEqual(context["drawdown_pct"], Decimal("0.10"))
        self.assertFalse(context["daily_loss_reached"])
        self.assertEqual(
            metrics.calls, ["current_quantity", "daily_loss", "drawdown"]
        )

    def test_account_evaluation_blocks_daily_loss_and_drawdown_from_metrics(self):
        metrics = StubMetrics(
            daily_loss=Decimal("600"),
            drawdown={
                "peak_equity": Decimal("12000"),
                "drawdown_pct": Decimal("0.30"),
                "limit_reached": True,
            },
        )
        errors, context = risk_engine.account_risk_evaluation(
            stub_account(),
            SimpleNamespace(id="inst"),
            "buy",
            Decimal("1"),
            Decimal("100"),
            metrics=metrics,
        )
        self.assertIn("daily_loss", errors)
        self.assertIn("drawdown", errors)
        self.assertTrue(context["daily_loss_reached"])
        self.assertTrue(context["drawdown_limit_reached"])

    def test_daily_loss_metric_is_not_queried_without_a_limit(self):
        metrics = StubMetrics()
        errors, context = risk_engine.account_risk_evaluation(
            stub_account(daily_loss_limit=None),
            SimpleNamespace(id="inst"),
            "buy",
            Decimal("1"),
            Decimal("100"),
            metrics=metrics,
        )
        self.assertEqual(errors, {})
        self.assertEqual(context["daily_loss"], Decimal("0"))
        self.assertNotIn("daily_loss", metrics.calls)

    def test_link_evaluation_uses_metrics_quantity_for_position_limits(self):
        link = SimpleNamespace(
            max_order_value=Decimal("50"), max_position_value=Decimal("150")
        )
        errors, context = risk_engine.link_risk_evaluation(
            link,
            stub_account(),
            SimpleNamespace(id="inst"),
            "buy",
            Decimal("1"),
            Decimal("100"),
            metrics=StubMetrics(quantity=Decimal("1")),
        )
        self.assertIn("order_value", errors)
        self.assertIn("position", errors)
        self.assertEqual(context["limits"]["max_position_value"], Decimal("150"))

    def test_link_evaluation_allows_risk_reducing_order_from_metrics_quantity(self):
        link = SimpleNamespace(
            max_order_value=Decimal("500"), max_position_value=Decimal("150")
        )
        errors, _ = risk_engine.link_risk_evaluation(
            link,
            stub_account(),
            SimpleNamespace(id="inst"),
            "buy",
            Decimal("1"),
            Decimal("100"),
            metrics=StubMetrics(quantity=Decimal("-1")),
        )
        self.assertEqual(errors, {})


class RiskEngineDatabaseTests(TestCase):
    """The gate records decisions itself while metrics stay injected."""

    def setUp(self):
        self.user = User.objects.create_user(email="riskengine@example.com")
        self.workspace = create_workspace(name="Risk Engine Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        price = Decimal("100")
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("10"),
        )
        self.account = paper_services.create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def test_evaluate_order_risk_combines_scopes_with_stub_metrics(self):
        link = SimpleNamespace(
            id=uuid.uuid4(),
            max_order_value=Decimal("50"),
            max_position_value=None,
        )
        metrics = StubMetrics(quantity=Decimal("3"))
        errors, reasons, context = risk_engine.evaluate_order_risk(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            price=Decimal("100"),
            source_link=link,
            metrics=metrics,
        )
        self.assertEqual(set(errors), {"order_value"})
        self.assertEqual([item["scope"] for item in reasons], ["strategy_link"])
        self.assertEqual(context["account"]["current_quantity"], Decimal("3"))
        self.assertEqual(context["strategy_link"]["limits"]["max_order_value"], Decimal("50"))
        self.assertNotIn("portfolio", context)

    def test_enforce_order_risk_records_blocked_decision_from_engine(self):
        type(self.account).objects.filter(pk=self.account.pk).update(
            max_order_value=Decimal("50")
        )
        self.account.refresh_from_db()
        with self.assertRaises(risk_engine.RiskBlocked) as caught:
            risk_engine.enforce_order_risk(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                price=Decimal("100"),
                order_type=PaperOrder.OrderType.MARKET,
                actor=self.user,
                metrics=StubMetrics(),
            )
        exc = caught.exception
        self.assertEqual(set(exc.message_dict), {"order_value"})
        self.assertEqual(exc.risk_reasons[0]["code"], "order_value")
        self.assertEqual(exc.risk_reasons[0]["scope"], "account")
        self.assertIn("account", exc.risk_context)
        decision = PaperRiskDecision.objects.get(account=self.account)
        self.assertEqual(decision.stage, PaperRiskDecision.Stage.PLACEMENT)
        self.assertEqual(decision.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(decision.quantity, Decimal("1"))
        self.assertEqual(decision.price, Decimal("100"))
        self.assertEqual(decision.reasons[0]["code"], "order_value")
        self.assertEqual(
            Decimal(str(decision.context["account"]["current_quantity"])), Decimal("0")
        )

    def test_enforce_order_risk_allowed_records_allowed_decision(self):
        decision = risk_engine.enforce_order_risk(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            price=Decimal("100"),
            order_type=PaperOrder.OrderType.MARKET,
            actor=self.user,
            metrics=StubMetrics(
                drawdown={
                    "peak_equity": Decimal("11000"),
                    "drawdown_pct": Decimal("0.05"),
                    "limit_reached": False,
                }
            ),
        )
        self.assertEqual(decision.outcome, PaperRiskDecision.Outcome.ALLOWED)
        self.assertEqual(decision.stage, PaperRiskDecision.Stage.PLACEMENT)
        self.assertEqual(decision.reasons, [])
        self.assertEqual(decision.context["account"]["peak_equity"], Decimal("11000"))
        self.assertEqual(PaperRiskDecision.objects.filter(account=self.account).count(), 1)

    def test_blocked_fill_writes_nothing_until_record_blocked_fill(self):
        type(self.account).objects.filter(pk=self.account.pk).update(
            max_order_value=Decimal("50")
        )
        self.account.refresh_from_db()
        order = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("1"),
            status=PaperOrder.Status.PENDING,
            created_by=self.user,
        )
        with self.assertRaises(risk_engine.RiskBlocked) as caught:
            risk_engine.enforce_fill_risk(
                order, Decimal("1"), Decimal("100"), metrics=StubMetrics()
            )
        self.assertFalse(PaperRiskDecision.objects.filter(account=self.account).exists())
        decision = risk_engine.record_blocked_fill(caught.exception, order)
        self.assertEqual(decision.stage, PaperRiskDecision.Stage.FILL)
        self.assertEqual(decision.outcome, PaperRiskDecision.Outcome.BLOCKED)
        self.assertEqual(decision.order_id, order.id)
        self.assertEqual(decision.quantity, Decimal("1"))
        self.assertEqual(decision.price, Decimal("100"))
        self.assertEqual(decision.created_by_id, order.created_by_id)

    def test_services_adapter_feeds_patched_live_metrics(self):
        drawdown = {
            "peak_equity": Decimal("9000"),
            "drawdown_pct": Decimal("0.10"),
            "limit_reached": False,
        }
        with (
            mock.patch.object(
                paper_services, "held_quantity", return_value=Decimal("4")
            ) as held,
            mock.patch.object(paper_services, "account_drawdown", return_value=drawdown),
            mock.patch.object(
                paper_services, "_daily_loss", return_value=Decimal("0")
            ),
        ):
            errors, reasons, context = paper_services._evaluate_order_risk(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                price=Decimal("100"),
            )
        self.assertEqual(errors, {})
        self.assertEqual(reasons, [])
        self.assertEqual(context["account"]["current_quantity"], Decimal("4"))
        self.assertEqual(context["account"]["peak_equity"], Decimal("9000"))
        held.assert_called_once_with(self.account, self.instrument)