"""Shared risk-limit checks for paper and broker order paths."""

from decimal import Decimal

from django.core.exceptions import ValidationError


def _limit_text(value) -> str:
    return format(Decimal(str(value)), "f")


def check_order_and_position_limits(
    *,
    quantity,
    side: str,
    price,
    current_quantity,
    max_order_value=None,
    max_position_value=None,
    order_label: str = "strategy link",
) -> dict:
    """Return limit errors for one order; an empty dict means it is allowed."""
    errors: dict[str, str] = {}
    if price is None:
        if max_order_value is not None or max_position_value is not None:
            errors["price"] = (
                "No price is available to check the strategy link risk limits."
                if order_label == "strategy link"
                else f"No price is available to check the {order_label} risk limits."
            )
        return errors
    price = Decimal(str(price))
    quantity = Decimal(str(quantity))
    notional = quantity * price
    if max_order_value is not None and notional > Decimal(str(max_order_value)):
        errors["order_value"] = (
            f"Order value exceeds the {order_label} maximum order value."
        )
    delta = quantity if side in ("buy", "BUY", "Buy") else -quantity
    current = Decimal(str(current_quantity))
    new_quantity = current + delta
    increasing = abs(new_quantity) > abs(current)
    if increasing and max_position_value is not None:
        if abs(new_quantity) * price > Decimal(str(max_position_value)):
            errors["position"] = (
                f"Position value would exceed the {order_label} maximum position value."
            )
    return errors


def strategy_link_risk_limit_errors(
    *,
    max_order_value=None,
    max_position_value=None,
    quantity,
    side,
    price,
    current_quantity,
) -> dict:
    """Return limit errors for one strategy link order; empty means allowed."""
    return check_order_and_position_limits(
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current_quantity,
        max_order_value=max_order_value,
        max_position_value=max_position_value,
        order_label="strategy link",
    )


def check_strategy_link_risk_limits(
    *,
    max_order_value=None,
    max_position_value=None,
    quantity,
    side,
    price,
    current_quantity,
) -> None:
    """Raise ``ValidationError`` when an order breaks a strategy link risk limit."""
    errors = strategy_link_risk_limit_errors(
        max_order_value=max_order_value,
        max_position_value=max_position_value,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current_quantity,
    )
    if errors:
        raise ValidationError(errors)


def account_risk_limit_errors(
    *,
    account,
    quantity,
    side,
    price,
    current_quantity,
    daily_loss_reached: bool = False,
    drawdown_reached: bool = False,
) -> dict:
    """Return limit errors for one account order; an empty dict means allowed."""
    errors = check_order_and_position_limits(
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current_quantity,
        max_order_value=account.max_order_value,
        max_position_value=account.max_position_value,
        order_label="account",
    )
    increasing = False
    if price is not None:
        delta = Decimal(str(quantity)) if side in ("buy", "BUY", "Buy") else -Decimal(str(quantity))
        current = Decimal(str(current_quantity))
        increasing = abs(current + delta) > abs(current)
    if increasing and account.daily_loss_limit is not None and daily_loss_reached:
        errors["daily_loss"] = (
            "Daily loss limit reached. New risk is blocked until the next UTC day."
        )
    if (
        increasing
        and getattr(account, "max_drawdown_pct", None) is not None
        and drawdown_reached
    ):
        errors["drawdown"] = (
            "Drawdown limit reached. New risk is blocked until the drawdown recovers."
        )
    return errors


def check_account_risk_limits(
    *,
    account,
    quantity,
    side,
    price,
    current_quantity,
    daily_loss_reached: bool = False,
    drawdown_reached: bool = False,
) -> None:
    """Raise ``ValidationError`` when an order breaks an account risk limit."""
    errors = account_risk_limit_errors(
        account=account,
        quantity=quantity,
        side=side,
        price=price,
        current_quantity=current_quantity,
        daily_loss_reached=daily_loss_reached,
        drawdown_reached=drawdown_reached,
    )
    if errors:
        raise ValidationError(errors)
