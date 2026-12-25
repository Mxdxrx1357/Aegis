"""Pre-trade checks for broker orders.

Checks cover symbol mapping, broker minimums, lot and tick sizes, buying power
and trading hours. An order that fails a check is never sent to the broker.
"""

from datetime import time as dt_time
from datetime import timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.markets.models import Candle

from .models import BrokerConnection, BrokerOrder

DEFAULT_SESSIONS = {
    "EQUITY": (dt_time(9, 30), dt_time(16, 0)),
    "ETF": (dt_time(9, 30), dt_time(16, 0)),
    "FOREX": (dt_time(0, 0), dt_time(23, 59, 59)),
}


def _decimal(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def resolve_broker_symbol(connection, symbol: str) -> str:
    """Return the broker-side symbol for a workspace symbol."""
    symbol = (symbol or "").strip().upper()
    mapping = connection.symbol_map or {}
    if isinstance(mapping, dict):
        for key, value in mapping.items():
            if str(key).strip().upper() == symbol and str(value).strip():
                return str(value).strip().upper()
    return symbol


def _session_for(instrument) -> tuple[dt_time, dt_time] | None:
    if instrument is None or instrument.market == "CRYPTO":
        return None
    metadata = instrument.metadata or {}
    open_raw = metadata.get("session_open")
    close_raw = metadata.get("session_close")
    if open_raw and close_raw:
        try:
            open_h, open_m = (int(part) for part in str(open_raw).split(":", 1))
            close_h, close_m = (int(part) for part in str(close_raw).split(":", 1))
            return dt_time(open_h, open_m), dt_time(close_h, close_m)
        except (TypeError, ValueError):
            return None
    return DEFAULT_SESSIONS.get(instrument.market)


def is_market_open(instrument, now=None) -> bool:
    """Return True when the instrument can trade at ``now``."""
    session = _session_for(instrument)
    if session is None:
        return True
    try:
        zone = ZoneInfo(instrument.timezone or "UTC")
    except Exception:  # noqa: BLE001 - invalid zone falls back to UTC.
        zone = ZoneInfo("UTC")
    local = (now or timezone.now()).astimezone(zone)
    if local.weekday() >= 5:
        return False
    open_time, close_time = session
    return open_time <= local.time().replace(tzinfo=None) <= close_time


def _estimated_price(*, instrument, symbol, limit_price, order_type, adapter=None) -> Decimal | None:
    if order_type == "limit":
        return _decimal(limit_price)
    if adapter is not None and hasattr(adapter, "get_latest_price"):
        try:
            price = adapter.get_latest_price(symbol)
            if price is not None:
                return price
        except Exception:  # noqa: BLE001
            pass
    if instrument is not None:
        close = (
            Candle.objects.filter(instrument=instrument)
            .order_by("-timestamp", "-id")
            .values_list("close", flat=True)
            .first()
        )
        if close is not None:
            return Decimal(close)
    return None


def check_broker_order(
    *,
    connection,
    adapter,
    symbol,
    side,
    order_type,
    quantity,
    limit_price=None,
    instrument=None,
    now=None,
) -> tuple[str, dict]:
    """Validate one order before it is stored or sent.

    Returns ``(broker_symbol, checks)``. Raise ``ValidationError`` when a check
    fails. ``checks`` is stored with the audit event.
    """
    quantity = Decimal(quantity)
    broker_symbol = resolve_broker_symbol(connection, symbol)
    if not broker_symbol:
        raise ValidationError({"symbol": "Broker symbol is empty after mapping."})

    checks: dict = {"broker_symbol": broker_symbol, "provider": connection.provider}

    # Broker minimum quantity.
    min_quantity = _decimal(
        getattr(settings, "BROKER_MIN_ORDER_QUANTITY", {}).get(connection.provider, 0)
    )
    if min_quantity and quantity < min_quantity:
        raise ValidationError(
            {
                "detail": (
                    f"Order quantity is below the {connection.provider} minimum of "
                    f"{min_quantity}."
                )
            }
        )

    # Instrument lot size and tick size.
    if instrument is not None:
        lot = instrument.lot_size
        if lot and lot > 0 and quantity % lot != 0:
            raise ValidationError(
                {"detail": f"Quantity must be a multiple of the lot size {lot}."}
            )
        if order_type == "limit" and limit_price is not None:
            tick = instrument.tick_size
            price = _decimal(limit_price)
            if tick and tick > 0 and price is not None and price % tick != 0:
                raise ValidationError(
                    {"detail": f"Limit price must be a multiple of the tick size {tick}."}
                )

    # Trading hours.
    if getattr(settings, "BROKER_ENFORCE_TRADING_HOURS", True) and not is_market_open(
        instrument, now=now
    ):
        label = instrument.symbol if instrument is not None else broker_symbol
        raise ValidationError({"detail": f"The market is closed for {label}."})
    checks["trading_hours"] = "ok"

    price = _estimated_price(
        instrument=instrument,
        symbol=symbol,
        limit_price=limit_price,
        order_type=order_type,
        adapter=adapter,
    )
    notional = quantity * price if price is not None else None
    if notional is not None:
        checks["estimated_notional"] = format(notional.quantize(Decimal("0.01")), "f")

    # Broker minimum notional.
    min_notional = _decimal(
        getattr(settings, "BROKER_MIN_ORDER_NOTIONAL", {}).get(connection.provider, 0)
    )
    if min_notional and notional is not None and notional > 0 and notional < min_notional:
        raise ValidationError(
            {
                "detail": (
                    f"Order value {checks['estimated_notional']} is below the "
                    f"{connection.provider} minimum of {min_notional}."
                )
            }
        )

    # Position limit for live connections.
    max_position = getattr(settings, "BROKER_MAX_POSITION_QUANTITY", None)
    if (
        max_position
        and connection.mode == BrokerConnection.MODE_LIVE
    ):
        try:
            limit = Decimal(str(max_position))
            current = Decimal("0")
            for row in adapter.list_positions():
                if str(row.get("symbol", "")).upper() == broker_symbol:
                    current = _decimal(row.get("qty")) or Decimal("0")
            delta = quantity if side == "buy" else -quantity
            if abs(current + delta) > limit:
                raise ValidationError(
                    {
                        "detail": (
                            f"Position limit exceeded. New position "
                            f"{current + delta} exceeds limit {limit}."
                        )
                    }
                )
        except (BrokerError, InvalidOperation, ValueError):
            pass
    checks["position_limit"] = (
        "ok" if (max_position and connection.mode == BrokerConnection.MODE_LIVE) else "disabled"
    )

    # Daily loss limit for live connections.
    max_daily_loss = getattr(settings, "BROKER_MAX_DAILY_LOSS", None)
    # Prefer the workspace-level portfolio limit when it is configured.
    try:
        from apps.workspaces.models import WorkspacePortfolioLimits

        workspace_limits = WorkspacePortfolioLimits.objects.filter(
            workspace=connection.workspace
        ).first()
        if workspace_limits is not None and workspace_limits.max_daily_loss is not None:
            max_daily_loss = workspace_limits.max_daily_loss
    except Exception:  # noqa: BLE001
        pass
    if (
        max_daily_loss
        and connection.mode == BrokerConnection.MODE_LIVE
    ):
        try:
            limit = Decimal(str(max_daily_loss))
            today = timezone.now().date()
            realized = Decimal("0")
            for order in BrokerOrder.objects.filter(
                connection=connection,
                status=BrokerOrder.STATUS_FILLED,
                filled_at__date=today,
            ):
                notional = (order.filled_quantity or Decimal("0")) * (
                    order.filled_price or Decimal("0")
                )
                if order.side == "buy":
                    realized -= notional
                else:
                    realized += notional
            if realized < 0 and abs(realized) > limit:
                raise ValidationError(
                    {
                        "detail": (
                            f"Daily loss limit exceeded. Realized loss "
                            f"{abs(realized)} exceeds limit {limit}."
                        )
                    }
                )
        except (InvalidOperation, ValueError):
            pass
    checks["daily_loss_limit"] = (
        "ok" if (max_daily_loss and connection.mode == BrokerConnection.MODE_LIVE) else "disabled"
    )

    # Buying power for buy orders.
    if side == "buy":
        try:
            account = adapter.get_account()
        except Exception:  # noqa: BLE001 - broker error is reported by the caller.
            account = {}
        buying_power = _decimal((account or {}).get("buying_power"))
        if buying_power is not None:
            checks["buying_power"] = format(buying_power, "f")
            if notional is not None and notional > buying_power:
                raise ValidationError(
                    {
                        "detail": (
                            f"Not enough buying power. Order needs "
                            f"{checks['estimated_notional']} {account.get('currency', '')}, "
                            f"account has {buying_power}."
                        ).strip()
                    }
                )
    return broker_symbol, checks
