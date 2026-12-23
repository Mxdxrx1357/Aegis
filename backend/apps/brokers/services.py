"""Broker connection and live order services."""

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.workspaces.services import record_audit_event

from .adapters import BrokerError, get_adapter
from .crypto import encrypt_credentials
from .models import BrokerConnection, BrokerOrder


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
