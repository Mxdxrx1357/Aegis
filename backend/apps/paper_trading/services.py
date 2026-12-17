"""Paper trading business rules.

All order placement goes through ``place_order``. It finds the market price
from the latest stored candle close (ADR 0014), fills marketable orders and
stores pending limit orders. Pending limit orders fill later through
``process_pending_orders``.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.markets.models import Candle, Instrument
from apps.workspaces.models import Workspace

from .models import PaperAccount, PaperFill, PaperOrder

MONEY_QUANT = Decimal("0.0000000001")
QUANTITY_QUANT = Decimal("0.000000000001")


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


def _quantity(value: Decimal) -> Decimal:
    return Decimal(value).quantize(QUANTITY_QUANT)


def latest_price(instrument: Instrument) -> Decimal | None:
    """Return the close of the newest stored candle for ``instrument``."""
    candle = (
        Candle.objects.filter(instrument=instrument)
        .order_by("-timestamp", "-id")
        .only("close")
        .first()
    )
    return candle.close if candle is not None else None


def create_account(
    *,
    workspace: Workspace,
    name: str,
    initial_cash: Decimal = Decimal("10000"),
    base_currency: str = "USD",
    fee_rate: Decimal = Decimal("0.001"),
    created_by=None,
) -> PaperAccount:
    """Create a paper account with cash equal to ``initial_cash``."""
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Account name cannot be empty."})
    if PaperAccount.objects.filter(workspace=workspace, name=name).exists():
        raise ValidationError({"name": "A paper account with this name already exists in this workspace."})
    initial_cash = Decimal(initial_cash)
    fee_rate = Decimal(fee_rate)
    if initial_cash <= 0:
        raise ValidationError({"initial_cash": "Initial cash must be greater than zero."})
    if not (Decimal("0") <= fee_rate < Decimal("1")):
        raise ValidationError({"fee_rate": "Fee rate must be at least 0 and less than 1."})
    base_currency = (base_currency or "USD").strip().upper()
    if not base_currency:
        raise ValidationError({"base_currency": "Base currency cannot be empty."})
    return PaperAccount.objects.create(
        workspace=workspace,
        name=name,
        base_currency=base_currency,
        initial_cash=_money(initial_cash),
        cash=_money(initial_cash),
        fee_rate=fee_rate,
        created_by=created_by,
    )


def held_quantity(account: PaperAccount, instrument: Instrument) -> Decimal:
    """Return the unsigned quantity currently held long for ``instrument``."""
    bought = PaperFill.objects.filter(
        order__account=account,
        order__instrument=instrument,
        order__side=PaperOrder.Side.BUY,
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    sold = PaperFill.objects.filter(
        order__account=account,
        order__instrument=instrument,
        order__side=PaperOrder.Side.SELL,
    ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    return bought - sold


def _validate_order_inputs(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity,
    order_type: str,
    limit_price,
) -> tuple[Decimal, Decimal | None]:
    errors = {}
    if not account.is_active:
        errors["account"] = "This paper account is not active."
    if side not in PaperOrder.Side.values:
        errors["side"] = "Side must be 'buy' or 'sell'."
    if order_type not in PaperOrder.OrderType.values:
        errors["order_type"] = "Order type must be 'market' or 'limit'."
    try:
        quantity = Decimal(quantity)
    except Exception:  # noqa: BLE001 - Decimal raises InvalidOperation or TypeError.
        errors["quantity"] = "Quantity must be a number."
        quantity = Decimal("0")
    if quantity <= 0:
        errors["quantity"] = "Quantity must be greater than zero."
    if order_type == PaperOrder.OrderType.LIMIT:
        if limit_price is None or limit_price == "":
            errors["limit_price"] = "Limit orders need a limit price."
            limit_price = None
        else:
            try:
                limit_price = Decimal(limit_price)
            except Exception:  # noqa: BLE001
                errors["limit_price"] = "Limit price must be a number."
                limit_price = None
            else:
                if limit_price <= 0:
                    errors["limit_price"] = "Limit price must be greater than zero."
    elif limit_price not in (None, ""):
        errors["limit_price"] = "Market orders must not have a limit price."
        limit_price = None
    if errors:
        raise ValidationError(errors)
    return _quantity(quantity), (_money(limit_price) if limit_price is not None else None)


def _fill_order(order: PaperOrder, price: Decimal) -> PaperFill:
    """Fill ``order`` at ``price`` and update account cash. Call inside a transaction."""
    account = order.account
    now = timezone.now()
    notional = order.quantity * price
    fee = _money(notional * account.fee_rate)
    if order.side == PaperOrder.Side.BUY:
        total = _money(notional + fee)
        if account.cash < total:
            raise ValidationError({"quantity": "Insufficient cash for this order."})
        account.cash = _money(account.cash - total)
    else:
        held = held_quantity(account, order.instrument)
        if order.quantity > held:
            raise ValidationError({"quantity": "You cannot sell more than you hold."})
        account.cash = _money(account.cash + notional - fee)
    account.save(update_fields=["cash", "updated_at"])
    order.status = PaperOrder.Status.FILLED
    order.filled_at = now
    order.reject_reason = ""
    order.save(update_fields=["status", "filled_at", "reject_reason", "updated_at"])
    return PaperFill.objects.create(
        order=order,
        quantity=order.quantity,
        price=price,
        fee=fee,
        filled_at=now,
    )


def place_order(
    *,
    account: PaperAccount,
    instrument: Instrument,
    side: str,
    quantity,
    order_type: str = PaperOrder.OrderType.MARKET,
    limit_price=None,
    created_by=None,
) -> PaperOrder:
    """Validate and place a paper order.

    Market orders fill at the latest candle close. Limit orders fill at their
    limit price when the market price crosses the limit, otherwise they stay
    pending. Raises ``ValidationError`` with a field key on bad input or
    insufficient cash/position; no order is stored in that case.
    """
    quantity, limit_price = _validate_order_inputs(
        account=account,
        instrument=instrument,
        side=side,
        quantity=quantity,
        order_type=order_type,
        limit_price=limit_price,
    )
    market_price = latest_price(instrument)
    if market_price is None:
        raise ValidationError(
            {"instrument": "No market price is available for this instrument yet."}
        )

    failure: ValidationError | None = None
    with transaction.atomic():
        account = PaperAccount.objects.select_for_update().get(pk=account.pk)
        order = PaperOrder.objects.create(
            account=account,
            instrument=instrument,
            side=side,
            order_type=order_type,
            quantity=quantity,
            limit_price=limit_price,
            status=PaperOrder.Status.PENDING,
            created_by=created_by,
        )
        if order_type == PaperOrder.OrderType.MARKET:
            _fill_order(order, _money(market_price))
        else:
            crosses = (
                side == PaperOrder.Side.BUY and market_price <= limit_price
            ) or (side == PaperOrder.Side.SELL and market_price >= limit_price)
            if crosses:
                try:
                    # A savepoint keeps the rejected order when the fill fails.
                    with transaction.atomic():
                        _fill_order(order, limit_price)
                except ValidationError as exc:
                    order.status = PaperOrder.Status.REJECTED
                    order.reject_reason = "Insufficient cash or position at fill time."
                    order.save(update_fields=["status", "reject_reason", "updated_at"])
                    failure = exc
    if failure is not None:
        raise failure
    order.refresh_from_db()
    return order


def cancel_order(*, account: PaperAccount, order: PaperOrder) -> PaperOrder:
    """Cancel a pending order. Non-pending orders raise ``ValidationError``."""
    if order.account_id != account.id:
        raise ValidationError({"order": "Order does not belong to this account."})
    if order.status != PaperOrder.Status.PENDING:
        raise ValidationError({"status": "Only pending orders can be cancelled."})
    with transaction.atomic():
        order.status = PaperOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
    return order


def process_pending_orders(*, account: PaperAccount | None = None) -> int:
    """Try to fill pending limit orders at the latest market price.

    Returns the number of orders that changed status. Orders that cross the
    limit but fail the cash or position check become rejected.
    """
    queryset = PaperOrder.objects.filter(status=PaperOrder.Status.PENDING).select_related(
        "account", "instrument"
    )
    if account is not None:
        queryset = queryset.filter(account=account)
    changed = 0
    for order in queryset:
        price = latest_price(order.instrument)
        if price is None:
            continue
        crosses = (
            order.side == PaperOrder.Side.BUY and price <= order.limit_price
        ) or (order.side == PaperOrder.Side.SELL and price >= order.limit_price)
        if not crosses:
            continue
        with transaction.atomic():
            locked = PaperAccount.objects.select_for_update().get(pk=order.account_id)
            order.account = locked
            try:
                _fill_order(order, order.limit_price)
            except ValidationError:
                order.status = PaperOrder.Status.REJECTED
                order.reject_reason = "Insufficient cash or position at fill time."
                order.save(update_fields=["status", "reject_reason", "updated_at"])
            changed += 1
    return changed


def _positions_for(account: PaperAccount) -> list[dict]:
    fills = (
        PaperFill.objects.filter(order__account=account)
        .select_related("order", "order__instrument")
        .order_by("filled_at", "id")
    )
    state: dict = {}
    for fill in fills:
        instrument = fill.order.instrument
        entry = state.setdefault(
            instrument.id,
            {
                "instrument": instrument,
                "quantity": Decimal("0"),
                "cost_total": Decimal("0"),
            },
        )
        if fill.order.side == PaperOrder.Side.BUY:
            entry["quantity"] += fill.quantity
            entry["cost_total"] += fill.quantity * fill.price
        else:
            average = (
                entry["cost_total"] / entry["quantity"] if entry["quantity"] > 0 else Decimal("0")
            )
            entry["quantity"] -= fill.quantity
            entry["cost_total"] -= average * fill.quantity
            if entry["quantity"] == 0:
                entry["cost_total"] = Decimal("0")

    positions = []
    for entry in state.values():
        if entry["quantity"] <= 0:
            continue
        instrument = entry["instrument"]
        market_price = latest_price(instrument)
        average_cost = entry["cost_total"] / entry["quantity"]
        market_value = (
            entry["quantity"] * market_price if market_price is not None else None
        )
        unrealized = (
            (market_price - average_cost) * entry["quantity"]
            if market_price is not None
            else None
        )
        positions.append(
            {
                "instrument_id": instrument.id,
                "symbol": instrument.symbol,
                "exchange": instrument.exchange,
                "quantity": _quantity(entry["quantity"]),
                "average_cost": _money(average_cost),
                "market_price": _money(market_price) if market_price is not None else None,
                "market_value": _money(market_value) if market_value is not None else None,
                "unrealized_pnl": _money(unrealized) if unrealized is not None else None,
            }
        )
    positions.sort(key=lambda item: item["symbol"])
    return positions


def account_snapshot(account: PaperAccount) -> dict:
    """Return cash, positions, equity and values for one account."""
    positions = _positions_for(account)
    positions_value = sum(
        (item["market_value"] for item in positions if item["market_value"] is not None),
        Decimal("0"),
    )
    return {
        "account": account,
        "positions": positions,
        "cash": account.cash,
        "positions_value": _money(positions_value),
        "equity": _money(account.cash + positions_value),
    }
