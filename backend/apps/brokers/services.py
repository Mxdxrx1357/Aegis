"""Broker connection and live order services."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.backtesting.engine import MAX_BACKTEST_CANDLES
from apps.markets.models import Candle
from apps.strategies.runner import (
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategySandboxError,
    run_strategy_version,
)
from apps.workspaces.services import record_audit_event

from .adapters import BrokerError, get_adapter
from .crypto import encrypt_credentials
from .models import BrokerConnection, BrokerOrder, BrokerStrategyLink

MAX_HISTORY_CANDLES = MAX_BACKTEST_CANDLES
MAX_CATCH_UP_CANDLES = 100
PROCESSING_STALE_AFTER = timedelta(minutes=5)


def _decimal(value, field: str, *, required=False, positive=False) -> Decimal | None:
    if value is None or value == "":
        if required:
            raise ValidationError({field: f"{field} is required."})
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError({field: f"{field} must be a number."}) from exc
    if positive and number <= 0:
        raise ValidationError({field: f"{field} must be greater than zero."})
    return number


def _audit(connection, action, actor, metadata=None):
    record_audit_event(
        workspace=connection.workspace,
        action=action,
        actor=actor,
        target_type="broker_connection",
        target_id=str(connection.id),
        metadata=metadata or {},
    )


def create_broker_connection(
    *,
    workspace,
    name: str,
    provider: str,
    mode: str = BrokerConnection.MODE_PAPER,
    credentials: dict | None = None,
    base_url: str = "",
    actor=None,
) -> BrokerConnection:
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Connection name cannot be empty."})
    providers = dict(BrokerConnection.PROVIDER_CHOICES)
    modes = dict(BrokerConnection.MODE_CHOICES)
    if provider not in providers:
        raise ValidationError({"provider": "Unsupported broker provider."})
    if mode not in modes:
        raise ValidationError({"mode": "Unsupported broker mode."})
    if mode == BrokerConnection.MODE_LIVE and not settings.ALLOW_LIVE_TRADING:
        raise ValidationError(
            {"mode": "Live trading is disabled on this server."}
        )
    if BrokerConnection.objects.filter(
        workspace=workspace, name=name, is_active=True
    ).exists():
        raise ValidationError({"name": "An active connection with this name exists."})
    credentials = credentials or {}
    if not isinstance(credentials, dict):
        raise ValidationError({"credentials": "Credentials must be an object."})
    if provider == BrokerConnection.PROVIDER_ALPACA:
        if not str(credentials.get("api_key", "")).strip() or not str(
            credentials.get("api_secret", "")
        ).strip():
            raise ValidationError(
                {"credentials": "Alpaca API key and secret are required."}
            )
    connection = BrokerConnection.objects.create(
        workspace=workspace,
        name=name,
        provider=provider,
        mode=mode,
        base_url=base_url or "",
        encrypted_credentials=encrypt_credentials(credentials),
        created_by=actor,
    )
    _audit(
        connection,
        "broker.connection_created",
        actor,
        {"name": name, "provider": provider, "mode": mode},
    )
    return connection


def verify_broker_connection(connection: BrokerConnection, actor=None) -> BrokerConnection:
    adapter = get_adapter(connection)
    connection.last_checked_at = timezone.now()
    try:
        adapter.verify()
    except BrokerError as exc:
        connection.status = BrokerConnection.STATUS_ERROR
        connection.last_error = str(exc)
        connection.save(
            update_fields=["status", "last_error", "last_checked_at", "updated_at"]
        )
        _audit(
            connection,
            "broker.connection_verified",
            actor,
            {"ok": False, "error": str(exc)},
        )
        raise ValidationError({"detail": str(exc)}) from exc
    connection.status = BrokerConnection.STATUS_CONNECTED
    connection.last_error = ""
    connection.save(
        update_fields=["status", "last_error", "last_checked_at", "updated_at"]
    )
    _audit(connection, "broker.connection_verified", actor, {"ok": True})
    return connection


def broker_account_snapshot(connection: BrokerConnection) -> dict:
    adapter = get_adapter(connection)
    try:
        account = adapter.get_account()
        positions = adapter.list_positions()
    except BrokerError as exc:
        raise ValidationError({"detail": str(exc)}) from exc
    return {
        "connection_id": str(connection.id),
        "provider": connection.provider,
        "mode": connection.mode,
        "account": account,
        "positions": positions,
    }


def disable_broker_connection(connection: BrokerConnection, actor=None) -> BrokerConnection:
    if connection.is_active:
        connection.is_active = False
        connection.save(update_fields=["is_active", "updated_at"])
        _audit(connection, "broker.connection_disabled", actor)
    return connection


def place_broker_order(
    *,
    connection: BrokerConnection,
    symbol: str,
    side: str,
    order_type: str,
    quantity,
    limit_price=None,
    instrument=None,
    actor=None,
) -> BrokerOrder:
    if not connection.is_active:
        raise ValidationError({"connection": "This connection is disabled."})
    if (
        connection.mode == BrokerConnection.MODE_LIVE
        and not settings.ALLOW_LIVE_TRADING
    ):
        raise ValidationError({"connection": "Live trading is disabled on this server."})
    symbol = (symbol or "").strip().upper()
    if not symbol:
        raise ValidationError({"symbol": "Symbol is required."})
    if side not in dict(BrokerOrder.SIDE_CHOICES):
        raise ValidationError({"side": "Side must be buy or sell."})
    if order_type not in dict(BrokerOrder.TYPE_CHOICES):
        raise ValidationError({"order_type": "Order type must be market or limit."})
    quantity = _decimal(quantity, "quantity", required=True, positive=True)
    limit_price = _decimal(
        limit_price,
        "limit_price",
        required=order_type == BrokerOrder.TYPE_LIMIT,
        positive=True,
    )
    order = BrokerOrder.objects.create(
        connection=connection,
        instrument=instrument,
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        limit_price=limit_price,
        created_by=actor,
        submitted_at=timezone.now(),
    )
    adapter = get_adapter(connection)
    try:
        result = adapter.submit_order(order)
    except BrokerError as exc:
        order.status = BrokerOrder.STATUS_REJECTED
        order.error = str(exc)
        order.save(update_fields=["status", "error", "updated_at"])
        _audit(
            connection,
            "broker.order_rejected",
            actor,
            {"symbol": symbol, "side": side, "error": str(exc)},
        )
        raise ValidationError({"detail": str(exc)}) from exc
    status = result.get("status", BrokerOrder.STATUS_SUBMITTED)
    if status not in dict(BrokerOrder.STATUS_CHOICES):
        status = BrokerOrder.STATUS_SUBMITTED
    order.broker_order_id = str(result.get("broker_order_id") or "")
    order.status = status
    order.filled_quantity = result.get("filled_quantity") or Decimal("0")
    order.filled_price = result.get("filled_price")
    if order.status == BrokerOrder.STATUS_FILLED:
        order.filled_at = timezone.now()
    order.save()
    _audit(
        connection,
        "broker.order_submitted",
        actor,
        {
            "symbol": symbol,
            "side": side,
            "order_type": order_type,
            "quantity": format(quantity, "f"),
            "status": order.status,
        },
    )
    return order


def cancel_broker_order(order: BrokerOrder, actor=None) -> BrokerOrder:
    if order.status not in {BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED}:
        raise ValidationError({"detail": "Only open orders can be canceled."})
    adapter = get_adapter(order.connection)
    try:
        adapter.cancel_order(order.broker_order_id)
    except BrokerError as exc:
        raise ValidationError({"detail": str(exc)}) from exc
    order.status = BrokerOrder.STATUS_CANCELED
    order.canceled_at = timezone.now()
    order.save(update_fields=["status", "canceled_at", "updated_at"])
    _audit(
        order.connection,
        "broker.order_canceled",
        actor,
        {"symbol": order.symbol, "side": order.side},
    )
    return order


def get_runner() -> StrategyRunner:
    """Return the runner for automatic broker strategy links."""
    from apps.strategies.runner_service import configured_runner

    return configured_runner()


def _latest_candle_time(instrument, timeframe):
    return (
        Candle.objects.filter(instrument=instrument, timeframe=timeframe)
        .order_by("-timestamp")
        .values_list("timestamp", flat=True)
        .first()
    )


def _error_text(exc) -> str:
    if hasattr(exc, "message_dict"):
        messages = []
        for values in exc.message_dict.values():
            messages.extend(str(value) for value in values)
        if messages:
            return " ".join(messages)
    messages = getattr(exc, "messages", None)
    if messages:
        return " ".join(str(message) for message in messages)
    return str(exc)


def create_broker_strategy_link(
    *,
    connection: BrokerConnection,
    strategy_version,
    instrument,
    timeframe: str,
    quantity,
    parameters=None,
    actor=None,
) -> BrokerStrategyLink:
    if not connection.is_active:
        raise ValidationError({"connection": "This connection is disabled."})
    if strategy_version.strategy.workspace_id != connection.workspace_id:
        raise ValidationError(
            {"strategy_version": "Strategy version must belong to this workspace."}
        )
    if timeframe not in Candle.Timeframe.values:
        raise ValidationError({"timeframe": "Unknown timeframe."})
    quantity_number = _decimal(quantity, "quantity", required=True, positive=True)
    parameters = parameters or {}
    if not isinstance(parameters, dict):
        raise ValidationError({"parameters": "Parameters must be a JSON object."})
    if BrokerStrategyLink.objects.filter(
        connection=connection,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
    ).exists():
        raise ValidationError({"detail": "This strategy link already exists."})
    link = BrokerStrategyLink.objects.create(
        connection=connection,
        strategy_version=strategy_version,
        instrument=instrument,
        timeframe=timeframe,
        quantity=quantity_number,
        parameters=parameters,
        last_candle_at=_latest_candle_time(instrument, timeframe),
        created_by=actor,
    )
    _audit(
        connection,
        "broker.strategy_link_created",
        actor,
        {
            "link_id": str(link.id),
            "strategy_version_id": str(strategy_version.id),
            "symbol": instrument.symbol,
            "timeframe": timeframe,
        },
    )
    return link


def update_broker_strategy_link(
    link: BrokerStrategyLink, data: dict, actor=None
) -> BrokerStrategyLink:
    fields = []
    if "is_active" in data:
        next_active = bool(data["is_active"])
        if next_active and not link.is_active:
            link.last_candle_at = _latest_candle_time(link.instrument, link.timeframe)
            fields.append("last_candle_at")
        link.is_active = next_active
        fields.append("is_active")
    if "quantity" in data:
        link.quantity = _decimal(
            data["quantity"], "quantity", required=True, positive=True
        )
        fields.append("quantity")
    if "parameters" in data:
        parameters = data["parameters"] or {}
        if not isinstance(parameters, dict):
            raise ValidationError({"parameters": "Parameters must be a JSON object."})
        link.parameters = parameters
        fields.append("parameters")
    if fields:
        link.save(update_fields=[*fields, "updated_at"])
        _audit(
            link.connection,
            "broker.strategy_link_updated",
            actor,
            {"link_id": str(link.id), "fields": fields},
        )
    return link


def delete_broker_strategy_link(link: BrokerStrategyLink, actor=None) -> None:
    connection = link.connection
    link_id = str(link.id)
    link.delete()
    _audit(connection, "broker.strategy_link_deleted", actor, {"link_id": link_id})


def _position_quantity(connection: BrokerConnection, symbol: str) -> Decimal:
    adapter = get_adapter(connection)
    positions = adapter.list_positions()
    total = Decimal("0")
    for item in positions:
        if str(item.get("symbol", "")).upper() != symbol.upper():
            continue
        try:
            total += Decimal(str(item.get("qty", "0")))
        except (InvalidOperation, ValueError):
            continue
    return total


def _finish_broker_link(
    link_id, candle_timestamp, *, signal=None, error: str = ""
) -> None:
    fields = {
        "last_error": (error or "")[:200],
        "processing_candle_at": None,
        "processing_started_at": None,
        "updated_at": timezone.now(),
    }
    if candle_timestamp is not None:
        fields["last_candle_at"] = candle_timestamp
    if signal is not None:
        fields["last_signal"] = signal
    with transaction.atomic():
        BrokerStrategyLink.objects.filter(pk=link_id).update(**fields)


def _process_broker_link_candle(
    link: BrokerStrategyLink, candle_timestamp, runner
) -> bool:
    now = timezone.now()
    with transaction.atomic():
        locked = (
            BrokerStrategyLink.objects.select_for_update()
            .select_related("connection", "instrument", "strategy_version")
            .filter(pk=link.pk)
            .first()
        )
        if locked is None or not locked.is_active or not locked.connection.is_active:
            return False
        if (
            locked.last_candle_at is not None
            and candle_timestamp <= locked.last_candle_at
        ):
            return False
        if (
            locked.processing_candle_at is not None
            and locked.processing_started_at is not None
            and now - locked.processing_started_at < PROCESSING_STALE_AFTER
        ):
            return False
        if not Candle.objects.filter(
            instrument=locked.instrument,
            timeframe=locked.timeframe,
            timestamp=candle_timestamp,
        ).exists():
            return False
        locked.processing_candle_at = candle_timestamp
        locked.processing_started_at = now
        locked.save(
            update_fields=["processing_candle_at", "processing_started_at", "updated_at"]
        )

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
    except (StrategyInputError, StrategyConcurrencyError) as exc:
        _finish_broker_link(
            locked.pk, candle_timestamp, error=_error_text(exc)
        )
        return True
    except (StrategySandboxError, StrategyOutputError):
        _finish_broker_link(
            locked.pk, candle_timestamp, error="The strategy sandbox failed."
        )
        return True

    signal = result.signals[-1]
    target = locked.quantity * Decimal(signal)
    error = ""
    try:
        held = _position_quantity(locked.connection, locked.instrument.symbol)
        if target > held:
            place_broker_order(
                connection=locked.connection,
                instrument=locked.instrument,
                symbol=locked.instrument.symbol,
                side=BrokerOrder.SIDE_BUY,
                order_type=BrokerOrder.TYPE_MARKET,
                quantity=target - held,
                actor=None,
            )
        elif target < held:
            place_broker_order(
                connection=locked.connection,
                instrument=locked.instrument,
                symbol=locked.instrument.symbol,
                side=BrokerOrder.SIDE_SELL,
                order_type=BrokerOrder.TYPE_MARKET,
                quantity=held - target,
                actor=None,
            )
    except (ValidationError, BrokerError) as exc:
        error = _error_text(exc)
    _finish_broker_link(locked.pk, candle_timestamp, signal=signal, error=error)
    if error:
        _audit(
            locked.connection,
            "broker.strategy_link_error",
            None,
            {"link_id": str(locked.id), "error": error[:200]},
        )
    return True


def _process_broker_link_candles(
    link: BrokerStrategyLink, runner, *, up_to=None, limit=MAX_CATCH_UP_CANDLES
) -> int:
    queryset = Candle.objects.filter(
        instrument_id=link.instrument_id, timeframe=link.timeframe
    )
    if link.last_candle_at is not None:
        queryset = queryset.filter(timestamp__gt=link.last_candle_at)
    if up_to is not None:
        queryset = queryset.filter(timestamp__lte=up_to)
    timestamps = list(
        queryset.order_by("timestamp").values_list("timestamp", flat=True)[:limit]
    )
    processed = 0
    for timestamp in timestamps:
        if _process_broker_link_candle(link, timestamp, runner):
            processed += 1
        link.refresh_from_db(
            fields=[
                "last_candle_at",
                "processing_candle_at",
                "processing_started_at",
                "is_active",
            ]
        )
        if not link.is_active or (
            link.last_candle_at is not None and link.last_candle_at < timestamp
        ):
            break
    return processed


def process_broker_strategy_links(
    *, instrument, timeframe: str, timestamps, runner: StrategyRunner | None = None
) -> int:
    """Run active broker strategy links for new candles."""
    timestamps = sorted({value for value in timestamps if value is not None})
    if not timestamps:
        return 0
    links = list(
        BrokerStrategyLink.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            is_active=True,
            connection__is_active=True,
        ).select_related("connection", "instrument", "strategy_version")
    )
    if not links:
        return 0
    if runner is None:
        runner = get_runner()
    up_to = timestamps[-1]
    processed = 0
    for link in links:
        processed += _process_broker_link_candles(link, runner, up_to=up_to)
    return processed


def catch_up_broker_strategy_links(
    *, runner: StrategyRunner | None = None
) -> int:
    """Process stored candles missed by broker strategy links."""
    links = list(
        BrokerStrategyLink.objects.filter(
            is_active=True, connection__is_active=True
        ).select_related("connection", "instrument", "strategy_version")
    )
    if not links:
        return 0
    if runner is None:
        runner = get_runner()
    processed = 0
    for link in links:
        processed += _process_broker_link_candles(link, runner)
    return processed
