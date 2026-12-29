"""Independent paper order risk gate.

The gate evaluates account, strategy-link and workspace portfolio limits for
one hypothetical order and records the decision. It deliberately imports no
service, OMS or strategy code: the account metrics it needs (held quantity,
daily loss, drawdown) come from an injected ``metrics`` adapter, so the gate
can be unit-tested with plain stubs and reasoned about without the paper
trading service layer. ``apps.paper_trading.services`` supplies the live
adapter and keeps thin wrappers with the historical private names.
"""

from decimal import Decimal
from typing import Protocol

from django.core.exceptions import ValidationError

from apps.markets.models import Candle, Instrument
from apps.workspaces.models import PORTFOLIO_LIMIT_FIELDS, WorkspacePortfolioLimits

from .models import (
    PaperAccount,
    PaperFill,
    PaperOrder,
    PaperRiskDecision,
    PaperStrategyLink,
)
from .risk_log import record_risk_decision

MONEY_QUANT = Decimal("0.0000000001")


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


class RiskMetrics(Protocol):
    """Account metrics the risk gate needs from its host service layer."""

    def current_quantity(self, account: PaperAccount, instrument: Instrument) -> Decimal:
        """Return the signed net quantity held for ``instrument``."""

    def daily_loss(self, account: PaperAccount) -> Decimal:
        """Return today's loss for ``account`` as a positive number."""

    def drawdown(self, account: PaperAccount) -> dict:
        """Return the account drawdown snapshot (``peak_equity``, ``drawdown_pct``,
        ``limit_reached``)."""


class RiskBlocked(ValidationError):
    """Validation error carrying the risk decision that blocked an order."""

    def __init__(
        self, errors: dict, *, reasons: list[dict], context: dict, quantity=None, price=None
    ):
        super().__init__(errors)
        self.risk_reasons = reasons
        self.risk_context = context
        self.risk_quantity = quantity
        self.risk_price = price


def account_risk_evaluation(
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    *,
    metrics: RiskMetrics,
) -> tuple[dict, dict]:
    """Return account risk-limit errors and the values they were checked against."""
    from apps.risk import account_risk_limit_errors

    current = metrics.current_quantity(account, instrument)
    daily_loss = (
        metrics.daily_loss(account) if account.daily_loss_limit is not None else Decimal("0")
    )
    daily_loss_reached = (
        account.daily_loss_limit is not None and daily_loss >= account.daily_loss_limit
    )
    drawdown = metrics.drawdown(account)
    drawdown_reached = drawdown["limit_reached"]
    errors = account_risk_limit_errors(
        account=account,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current,
        daily_loss_reached=daily_loss_reached,
        drawdown_reached=drawdown_reached,
    )
    context = {
        "current_quantity": current,
        "daily_loss": daily_loss,
        "daily_loss_reached": daily_loss_reached,
        "peak_equity": drawdown["peak_equity"],
        "drawdown_pct": drawdown["drawdown_pct"],
        "drawdown_limit_reached": drawdown_reached,
        "limits": {
            "max_order_value": account.max_order_value,
            "max_position_value": account.max_position_value,
            "daily_loss_limit": account.daily_loss_limit,
            "max_drawdown_pct": account.max_drawdown_pct,
        },
    }
    return errors, context


def link_risk_evaluation(
    source_link: PaperStrategyLink,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    *,
    metrics: RiskMetrics,
) -> tuple[dict, dict]:
    """Return strategy-link risk-limit errors and the limits checked."""
    from apps.risk import strategy_link_risk_limit_errors

    errors = strategy_link_risk_limit_errors(
        max_order_value=source_link.max_order_value,
        max_position_value=source_link.max_position_value,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=metrics.current_quantity(account, instrument),
    )
    context = {
        "limits": {
            "max_order_value": source_link.max_order_value,
            "max_position_value": source_link.max_position_value,
        },
    }
    return errors, context


def workspace_exposure_inputs(workspace_id):
    """Return signed quantities by account/instrument and link/instrument."""
    quantities_ai: dict = {}
    quantities_li: dict = {}
    instrument_ids: set = set()
    fills = (
        PaperFill.objects.filter(order__account__workspace_id=workspace_id)
        .select_related("order")
        .order_by("filled_at", "id")
    )
    for fill in fills:
        order = fill.order
        instrument_ids.add(order.instrument_id)
        signed = fill.quantity if order.side == PaperOrder.Side.BUY else -fill.quantity
        key = (order.account_id, order.instrument_id)
        quantities_ai[key] = quantities_ai.get(key, Decimal("0")) + signed
        if order.source_link_id:
            link_key = (order.source_link_id, order.instrument_id)
            quantities_li[link_key] = quantities_li.get(link_key, Decimal("0")) + signed
    prices = {}
    if instrument_ids:
        candles = (
            Candle.objects.filter(instrument_id__in=instrument_ids)
            .order_by("instrument_id", "-timestamp", "-id")
            .only("instrument_id", "close")
        )
        seen: set = set()
        for candle in candles:
            if candle.instrument_id in seen:
                continue
            seen.add(candle.instrument_id)
            prices[candle.instrument_id] = candle.close
    return quantities_ai, quantities_li, prices


def exposure_totals(
    quantities_ai: dict,
    quantities_li: dict,
    prices: dict,
    *,
    target_key=None,
    target_price: Decimal | None = None,
    target_link_key=None,
    delta: Decimal = Decimal("0"),
):
    """Value positions and apply one hypothetical order delta."""
    values_ai = {
        key: quantity * prices.get(key[1], Decimal("0"))
        for key, quantity in quantities_ai.items()
    }
    if target_key is not None:
        values_ai[target_key] = values_ai.get(target_key, Decimal("0")) + delta * target_price
    values_li = {
        key: quantity * prices.get(key[1], Decimal("0"))
        for key, quantity in quantities_li.items()
    }
    if target_link_key is not None:
        values_li[target_link_key] = (
            values_li.get(target_link_key, Decimal("0")) + delta * target_price
        )

    gross = sum((abs(value) for value in values_ai.values()), Decimal("0"))
    net = sum(values_ai.values(), Decimal("0"))
    by_instrument: dict = {}
    by_account: dict = {}
    for (account_id, instrument_id), value in values_ai.items():
        by_instrument[instrument_id] = by_instrument.get(
            instrument_id, Decimal("0")
        ) + abs(value)
        by_account[account_id] = by_account.get(account_id, Decimal("0")) + abs(value)
    by_link: dict = {}
    for (link_id, _instrument_id), value in values_li.items():
        by_link[link_id] = by_link.get(link_id, Decimal("0")) + abs(value)
    return {
        "gross": money(gross),
        "net": money(net),
        "by_instrument": {key: money(value) for key, value in by_instrument.items()},
        "by_account": {key: money(value) for key, value in by_account.items()},
        "by_link": {key: money(value) for key, value in by_link.items()},
    }


def portfolio_limit_evaluation(
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    *,
    source_link: PaperStrategyLink | None = None,
    metrics: RiskMetrics,
) -> tuple[dict, dict | None]:
    """Return workspace limit errors and a snapshot; no snapshot means no limits."""
    limits = WorkspacePortfolioLimits.objects.filter(workspace_id=account.workspace_id).first()
    if limits is None or not any(
        getattr(limits, field) is not None for field in PORTFOLIO_LIMIT_FIELDS
    ):
        return {}, None
    limit_snapshot = {
        field: getattr(limits, field) for field in PORTFOLIO_LIMIT_FIELDS
    }
    quantities_ai, quantities_li, prices = workspace_exposure_inputs(account.workspace_id)
    prices = dict(prices)
    prices[instrument.id] = price
    target_key = (account.id, instrument.id)
    old_quantity = quantities_ai.get(target_key, Decimal("0"))
    delta = quantity if side == PaperOrder.Side.BUY else -quantity
    new_quantity = old_quantity + delta
    # Position, allocation and exposure limits only block orders that increase
    # risk. Orders that reduce or close a position always pass.
    if abs(new_quantity) <= abs(old_quantity):
        return {}, {"risk_reducing": True, "limits": limit_snapshot}

    target_link_key = None
    if source_link is not None:
        target_link_key = (source_link.id, instrument.id)
    after = exposure_totals(
        quantities_ai,
        quantities_li,
        prices,
        target_key=target_key,
        target_price=price,
        target_link_key=target_link_key,
        delta=delta,
    )
    errors = {}
    if limits.max_gross_exposure is not None and after["gross"] > limits.max_gross_exposure:
        errors["portfolio_gross"] = (
            "Order would exceed the workspace gross exposure limit."
        )
    if limits.max_net_exposure is not None and abs(after["net"]) > limits.max_net_exposure:
        errors["portfolio_net"] = "Order would exceed the workspace net exposure limit."
    if (
        limits.max_instrument_exposure is not None
        and after["by_instrument"].get(instrument.id, Decimal("0"))
        > limits.max_instrument_exposure
    ):
        errors["portfolio_instrument"] = (
            "Order would exceed the workspace instrument exposure limit."
        )
    if (
        limits.max_account_exposure is not None
        and after["by_account"].get(account.id, Decimal("0")) > limits.max_account_exposure
    ):
        errors["portfolio_account"] = (
            "Order would exceed the workspace account allocation limit."
        )
    if (
        source_link is not None
        and limits.max_link_exposure is not None
        and after["by_link"].get(source_link.id, Decimal("0")) > limits.max_link_exposure
    ):
        errors["portfolio_link"] = "Order would exceed the workspace link allocation limit."
    workspace_loss = None
    if limits.max_daily_loss is not None:
        workspace_loss = sum(
            (
                metrics.daily_loss(item)
                for item in PaperAccount.objects.filter(workspace_id=account.workspace_id)
            ),
            Decimal("0"),
        )
        if workspace_loss >= limits.max_daily_loss:
            errors["portfolio_daily_loss"] = (
                "Workspace daily loss limit reached. New risk is blocked until the next UTC day."
            )
    context = {
        "limits": limit_snapshot,
        "gross": after["gross"],
        "net": after["net"],
        "instrument_exposure": after["by_instrument"].get(instrument.id, Decimal("0")),
        "account_exposure": after["by_account"].get(account.id, Decimal("0")),
        "workspace_daily_loss": workspace_loss,
    }
    if source_link is not None:
        context["link_exposure"] = after["by_link"].get(source_link.id, Decimal("0"))
    return errors, context


def evaluate_order_risk(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    source_link: PaperStrategyLink | None = None,
    metrics: RiskMetrics,
) -> tuple[dict, list[dict], dict]:
    """Evaluate account, strategy-link and workspace limits for one order."""
    errors: dict[str, str] = {}
    reasons: list[dict] = []
    context: dict = {}

    def collect(scope: str, scope_errors: dict, snapshot: dict | None) -> None:
        for code, message in (scope_errors or {}).items():
            reasons.append({"scope": scope, "code": code, "message": message})
            errors.setdefault(code, message)
        if snapshot is not None:
            context[scope] = snapshot

    account_errors, account_snapshot = account_risk_evaluation(
        account, instrument, side, quantity, price, metrics=metrics
    )
    collect("account", account_errors, account_snapshot)
    if source_link is not None:
        link_errors, link_snapshot = link_risk_evaluation(
            source_link, account, instrument, side, quantity, price, metrics=metrics
        )
        collect("strategy_link", link_errors, link_snapshot)
    portfolio_errors, portfolio_snapshot = portfolio_limit_evaluation(
        account,
        instrument,
        side,
        quantity,
        price,
        source_link=source_link,
        metrics=metrics,
    )
    collect("portfolio", portfolio_errors, portfolio_snapshot)
    return errors, reasons, context


def enforce_order_risk(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity: Decimal,
    price: Decimal,
    order_type: str,
    source_link: PaperStrategyLink | None = None,
    actor=None,
    correlation_id=None,
    metrics: RiskMetrics,
) -> PaperRiskDecision:
    """Evaluate limits at placement, append the decision and block on errors."""
    errors, reasons, context = evaluate_order_risk(
        account=account,
        instrument=instrument,
        side=side,
        quantity=quantity,
        price=price,
        source_link=source_link,
        metrics=metrics,
    )
    decision = record_risk_decision(
        account=account,
        instrument=instrument,
        source_link=source_link,
        order=None,
        stage=PaperRiskDecision.Stage.PLACEMENT,
        outcome=(
            PaperRiskDecision.Outcome.BLOCKED
            if errors
            else PaperRiskDecision.Outcome.ALLOWED
        ),
        reasons=reasons,
        context=context,
        side=side,
        order_type=order_type,
        quantity=quantity,
        price=price,
        actor=actor,
        correlation_id=correlation_id,
    )
    if errors:
        raise RiskBlocked(errors, reasons=reasons, context=context)
    return decision


def enforce_fill_risk(
    order: PaperOrder, quantity: Decimal, price: Decimal, *, metrics: RiskMetrics
) -> None:
    """Evaluate limits before a fill and append the decision when allowed.

    A blocked fill raises ``RiskBlocked`` without writing a row, so the caller
    can record it once it knows whether the order rejection commits.
    """
    errors, reasons, context = evaluate_order_risk(
        account=order.account,
        instrument=order.instrument,
        side=order.side,
        quantity=quantity,
        price=price,
        source_link=order.source_link,
        metrics=metrics,
    )
    if errors:
        raise RiskBlocked(
            errors,
            reasons=reasons,
            context=context,
            quantity=quantity,
            price=price,
        )
    record_risk_decision(
        account=order.account,
        instrument=order.instrument,
        source_link=order.source_link,
        order=order,
        stage=PaperRiskDecision.Stage.FILL,
        outcome=PaperRiskDecision.Outcome.ALLOWED,
        reasons=[],
        context=context,
        side=order.side,
        order_type=order.order_type,
        quantity=quantity,
        price=price,
        actor=order.created_by,
    )


def record_blocked_fill(exc: RiskBlocked, order: PaperOrder) -> PaperRiskDecision:
    """Append the blocked fill-stage decision carried by ``exc``."""
    return record_risk_decision(
        account=order.account,
        instrument=order.instrument,
        source_link=order.source_link,
        order=order,
        stage=PaperRiskDecision.Stage.FILL,
        outcome=PaperRiskDecision.Outcome.BLOCKED,
        reasons=exc.risk_reasons,
        context=exc.risk_context,
        side=order.side,
        order_type=order.order_type,
        quantity=(
            exc.risk_quantity if exc.risk_quantity is not None else order.quantity
        ),
        price=exc.risk_price,
        actor=order.created_by,
    )