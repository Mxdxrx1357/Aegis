"""Paper trading business rules.

All order placement goes through ``place_order``. It finds the market price
from the latest stored candle close (ADR 0014), fills marketable orders and
stores pending limit orders. Pending limit orders fill later through
``process_pending_orders``.
"""

import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.backtesting.engine import MAX_BACKTEST_CANDLES
from apps.markets.models import Candle, Instrument
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategySandboxError,
    run_strategy_version,
    validate_parameters,
)
from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import PaperAccount, PaperFill, PaperOrder, PaperStrategyLink

logger = logging.getLogger(__name__)
MONEY_QUANT = Decimal("0.0000000001")
QUANTITY_QUANT = Decimal("0.000000000001")
SANDBOX_FAILURE_MESSAGE = "The strategy sandbox failed."
MAX_HISTORY_CANDLES = MAX_BACKTEST_CANDLES


def get_runner() -> StrategyRunner:
    """Return the runner for automatic paper trading. Tests patch this function."""
    from apps.strategies.sandbox import DockerSandboxRunner

    return DockerSandboxRunner()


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
    with transaction.atomic():
        account = PaperAccount.objects.create(
            workspace=workspace,
            name=name,
            base_currency=base_currency,
            initial_cash=_money(initial_cash),
            cash=_money(initial_cash),
            fee_rate=fee_rate,
            created_by=created_by,
        )
        record_audit_event(
            workspace=workspace,
            action="paper_account.created",
            actor=created_by,
            target_type="paper_account",
            target_id=str(account.id),
            metadata={"name": account.name},
        )
    return account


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
            action = "paper_order.filled"
        else:
            crosses = (
                side == PaperOrder.Side.BUY and market_price <= limit_price
            ) or (side == PaperOrder.Side.SELL and market_price >= limit_price)
            action = "paper_order.placed"
            if crosses:
                try:
                    # A savepoint keeps the rejected order when the fill fails.
                    with transaction.atomic():
                        _fill_order(order, limit_price)
                    action = "paper_order.filled"
                except ValidationError as exc:
                    order.status = PaperOrder.Status.REJECTED
                    order.reject_reason = "Insufficient cash or position at fill time."
                    order.save(update_fields=["status", "reject_reason", "updated_at"])
                    action = "paper_order.rejected"
                    failure = exc
        record_audit_event(
            workspace=account.workspace,
            action=action,
            actor=created_by,
            target_type="paper_order",
            target_id=str(order.id),
            metadata={"status": order.status},
        )
    if failure is not None:
        raise failure
    order.refresh_from_db()
    return order


def cancel_order(*, account: PaperAccount, order: PaperOrder, actor=None) -> PaperOrder:
    """Cancel a pending order. Non-pending orders raise ``ValidationError``."""
    if order.account_id != account.id:
        raise ValidationError({"order": "Order does not belong to this account."})
    with transaction.atomic():
        locked = PaperOrder.objects.select_for_update().filter(pk=order.pk).first()
        if locked is None:
            raise ValidationError({"order": "Order does not exist."})
        if locked.status != PaperOrder.Status.PENDING:
            raise ValidationError({"status": "Only pending orders can be cancelled."})
        locked.status = PaperOrder.Status.CANCELLED
        locked.save(update_fields=["status", "updated_at"])
        record_audit_event(
            workspace=account.workspace,
            action="paper_order.cancelled",
            actor=actor,
            target_type="paper_order",
            target_id=str(locked.id),
            metadata={"status": locked.status},
        )
    return locked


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
        with transaction.atomic():
            # Lock the order and check its status again. Another worker or a
            # cancel request may have changed it since the query above.
            locked_order = (
                PaperOrder.objects.select_for_update()
                .select_related("account", "instrument")
                .filter(pk=order.pk, status=PaperOrder.Status.PENDING)
                .first()
            )
            if locked_order is None:
                continue
            price = latest_price(locked_order.instrument)
            if price is None:
                continue
            crosses = (
                locked_order.side == PaperOrder.Side.BUY and price <= locked_order.limit_price
            ) or (
                locked_order.side == PaperOrder.Side.SELL and price >= locked_order.limit_price
            )
            if not crosses:
                continue
            locked_account = PaperAccount.objects.select_for_update().get(
                pk=locked_order.account_id
            )
            locked_order.account = locked_account
            action = "paper_order.filled"
            try:
                _fill_order(locked_order, locked_order.limit_price)
            except ValidationError:
                locked_order.status = PaperOrder.Status.REJECTED
                locked_order.reject_reason = "Insufficient cash or position at fill time."
                locked_order.save(
                    update_fields=["status", "reject_reason", "updated_at"]
                )
                action = "paper_order.rejected"
            record_audit_event(
                workspace=locked_account.workspace,
                action=action,
                actor=None,
                target_type="paper_order",
                target_id=str(locked_order.id),
                metadata={"status": locked_order.status},
            )
            changed += 1
    return changed


def _latest_candle_time(instrument: Instrument, timeframe: str):
    return (
        Candle.objects.filter(instrument=instrument, timeframe=timeframe)
        .order_by("-timestamp")
        .values_list("timestamp", flat=True)
        .first()
    )


def _clean_parameters(parameters) -> dict:
    parameters = {} if parameters is None else parameters
    try:
        return dict(validate_parameters(parameters))
    except StrategyInputError as exc:
        raise ValidationError({"parameters": str(exc)}) from exc


def create_strategy_link(
    *,
    account: PaperAccount,
    strategy_version: StrategyVersion,
    instrument: Instrument,
    timeframe: str,
    quantity,
    parameters=None,
    created_by=None,
) -> PaperStrategyLink:
    """Link a strategy version to a paper account for automatic trading."""
    errors = {}
    if strategy_version.strategy.workspace_id != account.workspace_id:
        errors["strategy_version"] = "Strategy version must belong to this workspace."
    if timeframe not in Candle.Timeframe.values:
        errors["timeframe"] = "Unknown timeframe."
    try:
        quantity = Decimal(quantity)
    except Exception:  # noqa: BLE001 - Decimal raises InvalidOperation or TypeError.
        errors["quantity"] = "Quantity must be a number."
        quantity = Decimal("0")
    if quantity <= 0:
        errors["quantity"] = "Quantity must be greater than zero."
    if not account.is_active:
        errors["account"] = "This paper account is not active."
    if errors:
        raise ValidationError(errors)
    parameters = _clean_parameters(parameters)
    if PaperStrategyLink.objects.filter(
        account=account,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
    ).exists():
        raise ValidationError(
            {"strategy_version": "This strategy version is already linked to the account for this instrument and timeframe."}
        )
    with transaction.atomic():
        link = PaperStrategyLink.objects.create(
            account=account,
            strategy_version=strategy_version,
            instrument=instrument,
            timeframe=timeframe,
            quantity=_quantity(quantity),
            parameters=parameters,
            last_candle_at=_latest_candle_time(instrument, timeframe),
            created_by=created_by,
        )
        record_audit_event(
            workspace=account.workspace,
            action="paper_strategy_link.created",
            actor=created_by,
            target_type="paper_strategy_link",
            target_id=str(link.id),
            metadata={"timeframe": timeframe, "instrument": instrument.symbol},
        )
    return link


def update_strategy_link(
    *,
    link: PaperStrategyLink,
    is_active: bool | None = None,
    quantity=None,
    parameters=None,
    actor=None,
) -> PaperStrategyLink:
    """Change the active flag, order size or parameters of a link."""
    changes = {}
    if is_active is not None:
        changes["is_active"] = bool(is_active)
    if quantity is not None:
        try:
            value = Decimal(quantity)
        except Exception:  # noqa: BLE001
            raise ValidationError({"quantity": "Quantity must be a number."}) from None
        if value <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than zero."})
        changes["quantity"] = _quantity(value)
    if parameters is not None:
        changes["parameters"] = _clean_parameters(parameters)
    with transaction.atomic():
        locked = PaperStrategyLink.objects.select_for_update().get(pk=link.pk)
        for field, value in changes.items():
            setattr(locked, field, value)
        if changes:
            locked.save(update_fields=[*changes, "updated_at"])
            record_audit_event(
                workspace=locked.account.workspace,
                action="paper_strategy_link.updated",
                actor=actor,
                target_type="paper_strategy_link",
                target_id=str(locked.id),
                metadata={"is_active": locked.is_active},
            )
    return locked


def delete_strategy_link(*, link: PaperStrategyLink, actor=None) -> None:
    """Remove a link. Existing orders stay in the account."""
    with transaction.atomic():
        workspace = link.account.workspace
        link_id = str(link.id)
        link.delete()
        record_audit_event(
            workspace=workspace,
            action="paper_strategy_link.deleted",
            actor=actor,
            target_type="paper_strategy_link",
            target_id=link_id,
            metadata={},
        )


def _first_error_message(exc: ValidationError) -> str:
    if hasattr(exc, "message_dict"):
        messages = []
        for field_messages in exc.message_dict.values():
            messages.extend(field_messages)
        if messages:
            return str(messages[0])
    return str(exc.messages[0]) if exc.messages else str(exc)


def _set_link_result(link_id, *, signal=None, error=None, update_signal=False) -> None:
    fields = {"last_error": error or "", "updated_at": timezone.now()}
    if update_signal:
        fields["last_signal"] = signal
    PaperStrategyLink.objects.filter(pk=link_id).update(**fields)


def _process_link_candle(link: PaperStrategyLink, candle_timestamp, runner) -> bool:
    """Process one candle for one link. Return True when the candle was claimed."""
    with transaction.atomic():
        locked = (
            PaperStrategyLink.objects.select_for_update()
            .select_related("account", "instrument", "strategy_version")
            .filter(pk=link.pk)
            .first()
        )
        if locked is None or not locked.is_active or not locked.account.is_active:
            return False
        if locked.last_candle_at is not None and candle_timestamp <= locked.last_candle_at:
            return False
        if not Candle.objects.filter(
            instrument=locked.instrument,
            timeframe=locked.timeframe,
            timestamp=candle_timestamp,
        ).exists():
            return False
        # Claim the candle before running the sandbox. A second worker will
        # skip this candle, and a failure does not retry the same bar.
        locked.last_candle_at = candle_timestamp
        locked.save(update_fields=["last_candle_at", "updated_at"])

    candles = list(
        Candle.objects.filter(
            instrument=locked.instrument,
            timeframe=locked.timeframe,
            timestamp__lte=candle_timestamp,
        )
        .order_by("-timestamp")[:MAX_HISTORY_CANDLES]
    )
    candles.reverse()
    prices = [float(candle.close) for candle in candles]
    try:
        result = run_strategy_version(
            version=locked.strategy_version,
            prices=prices,
            parameters=locked.parameters or None,
            runner=runner,
        )
    except StrategyInputError as exc:
        _set_link_result(locked.pk, error=str(exc)[:200])
        return True
    except StrategyConcurrencyError as exc:
        _set_link_result(locked.pk, error=str(exc)[:200])
        return True
    except (StrategySandboxError, StrategyOutputError) as exc:
        logger.warning("Paper strategy link %s failed: %s", locked.pk, exc)
        _set_link_result(locked.pk, error=SANDBOX_FAILURE_MESSAGE)
        return True

    signal = result.signals[-1]
    # Paper trading is long-only. A short signal (-1) and a flat signal (0)
    # both close the long position.
    target = locked.quantity if signal == 1 else Decimal("0")
    held = held_quantity(locked.account, locked.instrument)
    error = ""
    try:
        if target > held:
            place_order(
                account=locked.account,
                instrument=locked.instrument,
                side=PaperOrder.Side.BUY,
                quantity=target - held,
                created_by=None,
            )
        elif target < held:
            place_order(
                account=locked.account,
                instrument=locked.instrument,
                side=PaperOrder.Side.SELL,
                quantity=held - target,
                created_by=None,
            )
    except ValidationError as exc:
        error = _first_error_message(exc)[:200]
    _set_link_result(locked.pk, signal=signal, error=error, update_signal=True)
    return True


def process_new_candles(
    *,
    instrument: Instrument,
    timeframe: str,
    timestamps,
    runner: StrategyRunner | None = None,
) -> int:
    """Run active strategy links when new candles for an instrument arrive.

    Returns the number of link-candle pairs claimed and processed. Each link
    handles a candle once, in timestamp order. A signal of 1 buys the link
    quantity. A signal of 0 or -1 closes the held position.
    """
    timestamps = sorted({timestamp for timestamp in timestamps if timestamp is not None})
    if not timestamps:
        return 0
    links = list(
        PaperStrategyLink.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            is_active=True,
            account__is_active=True,
        ).select_related("account", "instrument", "strategy_version")
    )
    if not links:
        return 0
    if runner is None:
        runner = get_runner()
    processed = 0
    for link in links:
        for timestamp in timestamps:
            if _process_link_candle(link, timestamp, runner):
                processed += 1
    return processed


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
