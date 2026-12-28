"""Broker connection and live order services."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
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
from apps.workspaces.models import Alert, Membership
from apps.workspaces.services import (
    raise_alert,
    record_audit_event,
    resolve_alerts,
)

from .adapters import BrokerError, get_adapter
from .crypto import encrypt_credentials
from .models import (
    BrokerConnection,
    BrokerIncident,
    BrokerOrder,
    BrokerReconciliationReport,
    BrokerStrategyLink,
)
from .notifications import notify_broker_changed
from .order_checks import check_broker_order, resolve_broker_symbol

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
    validate_broker_credentials(provider, credentials, base_url)
    live_fields = {}
    if mode == BrokerConnection.MODE_LIVE:
        now = timezone.now()
        live_fields = {
            "live_approval_status": (
                BrokerConnection.LIVE_APPROVAL_PENDING
                if settings.BROKER_REQUIRE_LIVE_APPROVAL
                else BrokerConnection.LIVE_APPROVAL_APPROVED
            ),
            "live_approval_requested_by": actor,
            "live_approval_requested_at": now,
            **(
                {"live_approved_by": actor, "live_approved_at": now}
                if not settings.BROKER_REQUIRE_LIVE_APPROVAL
                else {}
            ),
        }
    connection = BrokerConnection.objects.create(
        workspace=workspace,
        name=name,
        provider=provider,
        mode=mode,
        base_url=base_url or "",
        encrypted_credentials=encrypt_credentials(credentials),
        created_by=actor,
        **live_fields,
    )
    _audit(
        connection,
        "broker.connection_created",
        actor,
        {
            "name": name,
            "provider": provider,
            "mode": mode,
            "live_approval_status": connection.live_approval_status,
        },
    )
    return connection


def verify_broker_connection(connection: BrokerConnection, actor=None) -> BrokerConnection:
    connection.last_checked_at = timezone.now()
    try:
        adapter = get_adapter(connection)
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
        from .broker_ops import open_connection_incident

        open_connection_incident(
            connection, f"Connection check failed: {connection.name}", str(exc)
        )
        notify_broker_changed(connection.pk)
        raise ValidationError({"detail": str(exc)}) from exc
    connection.status = BrokerConnection.STATUS_CONNECTED
    connection.last_error = ""
    connection.save(
        update_fields=["status", "last_error", "last_checked_at", "updated_at"]
    )
    _audit(connection, "broker.connection_verified", actor, {"ok": True})
    resolve_alerts(
        workspace=connection.workspace,
        source_type="broker_connection",
        source_id=str(connection.pk),
        kind=Alert.Kind.BROKER_HEALTH,
    )
    from .broker_ops import _resolve_incidents

    _resolve_incidents(connection, BrokerIncident.KIND_CONNECTION_ERROR)
    notify_broker_changed(connection.pk)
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
        notify_broker_changed(connection.pk)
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
    strategy_link=None,
    client_order_id: str | None = None,
    actor=None,
    now=None,
    dry_run: bool | None = None,
    confirm: bool = False,
) -> BrokerOrder:
    client_order_id = str(client_order_id or "").strip()
    if dry_run is None:
        dry_run = bool(getattr(settings, "BROKER_LIVE_DRY_RUN", False))
    if len(client_order_id) > 120:
        raise ValidationError(
            {"client_order_id": "Client order id must be 120 characters or less."}
        )
    if client_order_id:
        existing = BrokerOrder.objects.filter(
            connection=connection, client_order_id=client_order_id
        ).first()
        if existing is not None:
            existing.idempotent_replay = True
            # If a previous attempt never recorded a broker id, try to recover
            # it from the broker before returning the replayed order.
            if not existing.broker_order_id and existing.status in (
                BrokerOrder.STATUS_PENDING,
                BrokerOrder.STATUS_SUBMITTED,
            ):
                from .broker_ops import _apply_broker_order_result as _apply

                adapter = get_adapter(connection)
                lookup = getattr(adapter, "get_order_by_client_order_id", None)
                if callable(lookup):
                    try:
                        recovered = lookup(client_order_id, symbol)
                    except BrokerError:
                        recovered = None
                    if recovered is not None:
                        _apply(existing, recovered)
                        existing.broker_order_id = str(
                            recovered.get("broker_order_id") or existing.broker_order_id
                        )
                        existing.save(update_fields=["status", "filled_quantity", "filled_price", "filled_at", "broker_order_id", "updated_at"])
            return existing
    if not connection.is_active:
        raise ValidationError({"connection": "This connection is disabled."})
    if (
        connection.mode == BrokerConnection.MODE_LIVE
        and connection.workspace.live_trading_paused
    ):
        raise ValidationError(
            {"connection": "Live trading is paused for this workspace."}
        )
    if (
        connection.mode == BrokerConnection.MODE_LIVE
        and not settings.ALLOW_LIVE_TRADING
    ):
        raise ValidationError({"connection": "Live trading is disabled on this server."})
    if connection.mode == BrokerConnection.MODE_LIVE:
        _require_live_approval(connection)
        if not confirm:
            raise ValidationError(
                {"confirm": "Live orders require explicit confirmation."}
            )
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
    if dry_run:
        order = BrokerOrder.objects.create(
            connection=connection,
            instrument=instrument,
            symbol=symbol,
            broker_symbol=resolve_broker_symbol(connection, symbol),
            side=side,
            order_type=order_type,
            quantity=quantity,
            limit_price=limit_price,
            client_order_id=client_order_id,
            created_by=actor,
            strategy_link=strategy_link,
            status=BrokerOrder.STATUS_DRY_RUN,
            submitted_at=timezone.now(),
        )
        _audit(
            connection,
            "broker.order_dry_run",
            actor,
            {
                "symbol": symbol,
                "side": side,
                "order_type": order_type,
                "quantity": format(quantity, "f"),
            },
        )
        notify_broker_changed(connection.pk)
        return order
    adapter = get_adapter(connection)
    try:
        broker_symbol, checks = check_broker_order(
            connection=connection,
            adapter=adapter,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            limit_price=limit_price,
            instrument=instrument,
            now=now,
        )
    except BrokerError as exc:
        raise ValidationError({"detail": str(exc)}) from exc
    try:
        order = BrokerOrder.objects.create(
            connection=connection,
            instrument=instrument,
            symbol=symbol,
            broker_symbol=broker_symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            limit_price=limit_price,
            client_order_id=client_order_id,
            created_by=actor,
            strategy_link=strategy_link,
            submitted_at=timezone.now(),
        )
    except IntegrityError:
        existing = BrokerOrder.objects.filter(
            connection=connection, client_order_id=client_order_id
        ).first()
        if existing is None:
            raise
        existing.idempotent_replay = True
        return existing
    try:
        result = adapter.submit_order(order)
    except BrokerError as exc:
        # A timeout or network error may hide a successful submission. Look
        # the order up by client order id before marking it rejected.
        recovered = None
        if client_order_id:
            lookup = getattr(adapter, "get_order_by_client_order_id", None)
            if callable(lookup):
                recovered = lookup(client_order_id, symbol)
        if recovered is not None:
            result = recovered
            order.error = ""
            # Fall through to normal result handling below.
        else:
            order.status = BrokerOrder.STATUS_REJECTED
            order.error = str(exc)
            order.save(update_fields=["status", "error", "updated_at"])
            from .broker_ops import _open_incident

            _open_incident(
                connection,
                BrokerIncident.KIND_ORDER_REJECTED,
                f"Broker rejected an order on {connection.name}",
                str(exc),
            )
            if connection.mode == BrokerConnection.MODE_LIVE:
                raise_alert(
                    workspace=connection.workspace,
                    kind="broker_order_rejected",
                    summary=f"Broker rejected an order on {connection.name}",
                    detail=str(exc),
                    source_type="broker_connection",
                    source_id=str(connection.pk),
                )
            _audit(
                connection,
                "broker.order_rejected",
                actor,
                {"symbol": symbol, "side": side, "error": str(exc)},
            )
            notify_broker_changed(connection.pk)
            raise ValidationError({"detail": str(exc)}) from exc
        # Normal result handling continues with `result`.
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
            "broker_symbol": broker_symbol,
            "side": side,
            "order_type": order_type,
            "quantity": format(quantity, "f"),
            "status": order.status,
            "checks": checks,
        },
    )
    notify_broker_changed(connection.pk)
    return order


def live_kill_switch_status(workspace) -> dict:
    """Return the workspace live pause state and count of open broker orders."""
    open_orders = BrokerOrder.objects.filter(
        connection__workspace=workspace,
        status__in=[BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED],
    )
    paused_by = workspace.live_trading_paused_by if workspace.live_trading_paused_by_id else None
    return {
        "paused": workspace.live_trading_paused,
        "paused_at": (
            workspace.live_trading_paused_at.isoformat()
            if workspace.live_trading_paused_at
            else None
        ),
        "paused_by_email": paused_by.email if paused_by else None,
        "reason": workspace.live_trading_pause_reason,
        "open_order_count": open_orders.count(),
    }


def pause_live_trading(*, workspace, actor=None, reason: str = "") -> dict:
    """Pause live broker trading for a workspace and cancel all open orders."""
    from django.core.exceptions import ValidationError as DjangoValidationError

    changed = not workspace.live_trading_paused
    if changed:
        workspace.live_trading_paused = True
        workspace.live_trading_paused_at = timezone.now()
        workspace.live_trading_paused_by = actor
        workspace.live_trading_pause_reason = (reason or "").strip()[:300]
        workspace.save(
            update_fields=[
                "live_trading_paused",
                "live_trading_paused_at",
                "live_trading_paused_by",
                "live_trading_pause_reason",
                "updated_at",
            ]
        )
        record_audit_event(
            workspace=workspace,
            action="broker.kill_switch_paused",
            actor=actor,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata={"reason": workspace.live_trading_pause_reason},
        )
        raise_alert(
            workspace=workspace,
            kind="broker_kill_switch",
            summary=f"Live trading paused on {workspace.name}",
            detail=workspace.live_trading_pause_reason or "Kill switch activated.",
            source_type="workspace",
            source_id=str(workspace.pk),
        )
    open_orders = list(
        BrokerOrder.objects.filter(
            connection__workspace=workspace,
            status__in=[BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED],
        )
        .select_related("connection")
        .order_by("created_at", "id")
    )
    canceled = []
    failed = []
    for order in open_orders:
        try:
            cancel_broker_order(order, actor=actor)
        except DjangoValidationError as exc:
            failed.append(
                {
                    "order_id": str(order.id),
                    "connection_id": str(order.connection_id),
                    "error": "; ".join(getattr(exc, "messages", [str(exc)])),
                }
            )
        else:
            canceled.append(str(order.id))
    payload = live_kill_switch_status(workspace)
    payload.update(
        {
            "canceled_order_ids": canceled,
            "failed_cancellations": failed,
        }
    )
    return payload


def resume_live_trading(*, workspace, actor=None) -> dict:
    """Clear the workspace live pause state."""
    if workspace.live_trading_paused:
        workspace.live_trading_paused = False
        workspace.live_trading_paused_at = None
        workspace.live_trading_paused_by = None
        workspace.live_trading_pause_reason = ""
        workspace.save(
            update_fields=[
                "live_trading_paused",
                "live_trading_paused_at",
                "live_trading_paused_by",
                "live_trading_pause_reason",
                "updated_at",
            ]
        )
        record_audit_event(
            workspace=workspace,
            action="broker.kill_switch_resumed",
            actor=actor,
            target_type="workspace",
            target_id=str(workspace.id),
            metadata={},
        )
    return live_kill_switch_status(workspace)


def cancel_broker_order(order: BrokerOrder, actor=None) -> BrokerOrder:
    if order.status not in {BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED}:
        raise ValidationError({"detail": "Only open orders can be canceled."})
    adapter = get_adapter(order.connection)
    try:
        adapter.cancel_order(
            order.broker_order_id, symbol=order.broker_symbol or order.symbol
        )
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
    notify_broker_changed(order.connection_id)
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
    max_order_value=None,
    max_position_value=None,
    actor=None,
) -> BrokerStrategyLink:
    if not connection.is_active:
        raise ValidationError({"connection": "This connection is disabled."})
    if connection.mode == BrokerConnection.MODE_LIVE:
        if not settings.ALLOW_LIVE_TRADING:
            raise ValidationError(
                {"connection": "Live trading is disabled on this server."}
            )
        _require_live_link_ready(connection, strategy_version)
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
        max_order_value=max_order_value,
        max_position_value=max_position_value,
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
            if link.connection.mode == BrokerConnection.MODE_LIVE:
                if not settings.ALLOW_LIVE_TRADING:
                    raise ValidationError(
                        {"connection": "Live trading is disabled on this server."}
                    )
                _require_live_link_ready(link.connection, link.strategy_version)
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
    if "max_order_value" in data:
        link.max_order_value = data["max_order_value"]
        fields.append("max_order_value")
    if "max_position_value" in data:
        link.max_position_value = data["max_position_value"]
        fields.append("max_position_value")
    if fields:
        link.save(update_fields=[*fields, "updated_at"])
        _audit(
            link.connection,
            "broker.strategy_link_updated",
            actor,
            {
                "link_id": str(link.id),
                "fields": fields,
                "max_order_value": (
                    None
                    if link.max_order_value is None
                    else format(link.max_order_value, "f")
                ),
                "max_position_value": (
                    None
                    if link.max_position_value is None
                    else format(link.max_position_value, "f")
                ),
            },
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

    if locked.connection.mode == BrokerConnection.MODE_LIVE and settings.ALLOW_LIVE_TRADING:
        from apps.strategies.services import require_live_version_approval

        try:
            require_live_version_approval(locked.strategy_version)
        except ValidationError as exc:
            _finish_broker_link(
                locked.pk, candle_timestamp, error=_error_text(exc)
            )
            return True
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
            trigger="broker",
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
    broker_symbol = resolve_broker_symbol(locked.connection, locked.instrument.symbol)
    try:
        held = _position_quantity(locked.connection, broker_symbol)
        price = None
        try:
            candle = Candle.objects.filter(instrument=locked.instrument).order_by("-timestamp").first()
            price = candle.close if candle is not None else None
        except Exception:  # noqa: BLE001
            price = None
        if target > held:
            quantity = target - held
            from apps.risk import check_strategy_link_risk_limits

            check_strategy_link_risk_limits(
                max_order_value=locked.max_order_value,
                max_position_value=locked.max_position_value,
                quantity=quantity,
                side="buy",
                price=price,
                current_quantity=held,
            )
            place_broker_order(
                connection=locked.connection,
                instrument=locked.instrument,
                symbol=locked.instrument.symbol,
                side=BrokerOrder.SIDE_BUY,
                order_type=BrokerOrder.TYPE_MARKET,
                quantity=quantity,
                client_order_id=(
                    f"link:{locked.id}:{candle_timestamp.isoformat()}:buy"
                ),
                actor=None,
            )
        elif target < held:
            quantity = held - target
            from apps.risk import check_strategy_link_risk_limits

            check_strategy_link_risk_limits(
                max_order_value=locked.max_order_value,
                max_position_value=locked.max_position_value,
                quantity=quantity,
                side="sell",
                price=price,
                current_quantity=held,
            )
            place_broker_order(
                connection=locked.connection,
                instrument=locked.instrument,
                symbol=locked.instrument.symbol,
                side=BrokerOrder.SIDE_SELL,
                order_type=BrokerOrder.TYPE_MARKET,
                quantity=quantity,
                client_order_id=(
                    f"link:{locked.id}:{candle_timestamp.isoformat()}:sell"
                ),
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


# --- Credential and permission checks ---------------------------------------

WITHDRAWAL_KEYS = {
    "withdraw",
    "withdrawals",
    "allow_withdrawals",
    "can_withdraw",
    "transfer",
    "transfers",
    "allow_transfers",
    "futures_transfer",
}


def validate_withdrawal_safe_credentials(credentials: dict) -> None:
    """Reject credentials that declare withdrawal or transfer permission."""
    for key, value in (credentials or {}).items():
        lowered = str(key).strip().lower()
        if lowered in WITHDRAWAL_KEYS or "withdraw" in lowered or "transfer" in lowered:
            if value not in (None, "", False, "false", "0", 0):
                raise ValidationError(
                    {
                        "credentials": (
                            "Use a trade-only API key. Withdrawal or transfer "
                            "permission is not allowed."
                        )
                    }
                )
        if lowered == "permissions" and isinstance(value, str):
            if "withdraw" in value.lower() or "transfer" in value.lower():
                raise ValidationError(
                    {
                        "credentials": (
                            "Use a trade-only API key. Withdrawal or transfer "
                            "permission is not allowed."
                        )
                    }
                )


def validate_broker_credentials(provider: str, credentials: dict, base_url: str = "") -> None:
    """Check that required credentials are present and withdrawal-safe."""
    validate_withdrawal_safe_credentials(credentials)
    if provider in {
        BrokerConnection.PROVIDER_ALPACA,
        BrokerConnection.PROVIDER_BINANCE,
    }:
        if not str(credentials.get("api_key", "")).strip() or not str(
            credentials.get("api_secret", "")
        ).strip():
            raise ValidationError(
                {"credentials": "API key and secret are required for this provider."}
            )
    elif provider == BrokerConnection.PROVIDER_INTERACTIVE_BROKERS:
        if not str(credentials.get("account_id", "")).strip():
            raise ValidationError(
                {"credentials": "Interactive Brokers account id is required."}
            )
    elif provider == BrokerConnection.PROVIDER_MT5_BRIDGE:
        if not (base_url or "").strip() and not str(
            credentials.get("base_url", "")
        ).strip():
            raise ValidationError(
                {"base_url": "MT5 bridge needs a base URL."}
            )


# --- Live approval (two-person rule) ----------------------------------------

def _require_live_approval(connection: BrokerConnection) -> None:
    if not getattr(settings, "BROKER_REQUIRE_LIVE_APPROVAL", True):
        return
    if (
        connection.live_approval_status != BrokerConnection.LIVE_APPROVAL_APPROVED
        or connection.live_approved_by_id is None
    ):
        raise ValidationError(
            {
                "connection": (
                    "This live connection needs approval by a second workspace member."
                )
            }
        )


def request_live_approval(connection: BrokerConnection, actor=None) -> BrokerConnection:
    if not settings.ALLOW_LIVE_TRADING:
        raise ValidationError({"detail": "Live trading is disabled on this server."})
    now = timezone.now()
    with transaction.atomic():
        locked = BrokerConnection.objects.select_for_update().get(pk=connection.pk)
        if locked.workspace.live_trading_paused:
            raise ValidationError(
                {"detail": "Live trading is paused for this workspace."}
            )
        if locked.mode != BrokerConnection.MODE_LIVE:
            raise ValidationError({"detail": "Only a live connection needs approval."})
        locked.live_approval_status = BrokerConnection.LIVE_APPROVAL_PENDING
        locked.live_approval_requested_by = actor
        locked.live_approval_requested_at = now
        locked.live_approved_by = None
        locked.live_approved_at = None
        locked.live_rejection_reason = ""
        locked.save(
            update_fields=[
                "live_approval_status",
                "live_approval_requested_by",
                "live_approval_requested_at",
                "live_approved_by",
                "live_approved_at",
                "live_rejection_reason",
                "updated_at",
            ]
        )
        _audit(
            locked,
            "broker.live_approval_requested",
            actor,
            {"status": locked.live_approval_status},
        )
    return locked


def approve_live_approval(
    connection: BrokerConnection, actor, *, accept_risk: bool = False
) -> BrokerConnection:
    if not settings.ALLOW_LIVE_TRADING:
        raise ValidationError({"detail": "Live trading is disabled on this server."})
    if actor is None:
        raise ValidationError({"detail": "An approver is required."})
    if not accept_risk:
        raise ValidationError(
            {"accept_risk": "Confirm the live trading risk terms before approval."}
        )
    with transaction.atomic():
        locked = BrokerConnection.objects.select_for_update().get(pk=connection.pk)
        if not Membership.objects.filter(
            workspace=locked.workspace,
            user=actor,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN],
        ).exists():
            raise ValidationError(
                {"detail": "Approver must be a workspace owner or admin."}
            )
        if locked.workspace.live_trading_paused:
            raise ValidationError(
                {"detail": "Live trading is paused for this workspace."}
            )
        if locked.mode != BrokerConnection.MODE_LIVE:
            raise ValidationError({"detail": "Only a live connection needs approval."})
        if locked.live_approval_status != BrokerConnection.LIVE_APPROVAL_PENDING:
            raise ValidationError({"detail": "No live approval request is pending."})
        if locked.live_approval_requested_by_id == actor.id:
            raise ValidationError(
                {"detail": "A different workspace member must approve live mode."}
            )
        locked.live_approval_status = BrokerConnection.LIVE_APPROVAL_APPROVED
        locked.live_approved_by = actor
        locked.live_approved_at = timezone.now()
        locked.live_rejection_reason = ""
        locked.save(
            update_fields=[
                "live_approval_status",
                "live_approved_by",
                "live_approved_at",
                "live_rejection_reason",
                "updated_at",
            ]
        )
        _audit(
            locked,
            "broker.live_approval_granted",
            actor,
            {
                "terms_version": getattr(settings, "BROKER_LIVE_TERMS_VERSION", ""),
                "risk_acknowledged": True,
            },
        )
    return locked


def reject_live_approval(
    connection: BrokerConnection, actor, reason: str = ""
) -> BrokerConnection:
    with transaction.atomic():
        locked = BrokerConnection.objects.select_for_update().get(pk=connection.pk)
        if locked.mode != BrokerConnection.MODE_LIVE:
            raise ValidationError({"detail": "Only a live connection needs approval."})
        if locked.live_approval_status != BrokerConnection.LIVE_APPROVAL_PENDING:
            raise ValidationError({"detail": "No live approval request is pending."})
        locked.live_approval_status = BrokerConnection.LIVE_APPROVAL_REJECTED
        locked.live_approved_by = None
        locked.live_approved_at = None
        locked.live_rejection_reason = (reason or "")[:300]
        locked.save(
            update_fields=[
                "live_approval_status",
                "live_approved_by",
                "live_approved_at",
                "live_rejection_reason",
                "updated_at",
            ]
        )
        _audit(
            locked,
            "broker.live_approval_rejected",
            actor,
            {"reason": locked.live_rejection_reason},
        )
    return locked




def live_promotion_checklist(connection) -> dict:
    """Return a readiness checklist for promoting a broker connection to live."""
    checks = []

    def add(key, ok, detail):
        checks.append({"key": key, "ok": bool(ok), "detail": detail})

    add(
        "live_trading_enabled",
        bool(getattr(settings, "ALLOW_LIVE_TRADING", False)),
        "ALLOW_LIVE_TRADING must be enabled in the environment.",
    )
    add(
        "credentials_present",
        bool(getattr(connection, "encrypted_credentials", "")),
        "Broker credentials must be stored on the connection.",
    )
    add(
        "live_approval_approved",
        connection.live_approval_status == BrokerConnection.LIVE_APPROVAL_APPROVED,
        "Two-person live approval must be approved.",
    )
    add(
        "connection_connected",
        connection.status == BrokerConnection.STATUS_CONNECTED and connection.is_active,
        "Connection must be verified and active.",
    )
    kill = live_kill_switch_status(connection.workspace)
    add(
        "kill_switch_inactive",
        not kill["paused"],
        "Workspace live trading must not be paused.",
    )
    open_incidents = BrokerIncident.objects.filter(
        connection=connection, status=BrokerIncident.STATUS_OPEN
    ).count()
    add(
        "no_open_incidents",
        open_incidents == 0,
        "There must be no open broker incidents.",
    )
    workspace = connection.workspace
    try:
        limits = workspace.portfolio_limits
    except Exception:  # noqa: BLE001 - no limits row yet
        limits = None
    max_daily_loss = limits.max_daily_loss if limits is not None else None
    add(
        "daily_loss_limit_set",
        max_daily_loss is not None and max_daily_loss > 0,
        "Workspace max daily loss must be configured.",
    )
    latest_report = (
        BrokerReconciliationReport.objects.filter(connection=connection)
        .order_by("-created_at")
        .first()
    )
    add(
        "reconciliation_clean",
        latest_report is not None
        and latest_report.status == BrokerReconciliationReport.STATUS_OK,
        "Latest reconciliation must be clean.",
    )
    ready = all(c["ok"] for c in checks)
    return {"connection_id": str(connection.pk), "ready": ready, "checks": checks}


def live_link_readiness(connection, strategy_version=None) -> dict:
    """Connection checklist plus strategy backtest, approval and paper history."""
    base = live_promotion_checklist(connection)
    checks = list(base["checks"])

    def add(key, ok, detail):
        checks.append({"key": key, "ok": bool(ok), "detail": detail})

    if strategy_version is not None:
        from apps.backtesting.models import BacktestRun
        from apps.paper_trading.models import PaperFill
        from apps.strategies.services import require_live_version_approval

        add(
            "backtest_completed",
            BacktestRun.objects.filter(
                workspace=connection.workspace,
                strategy_version=strategy_version,
                status=BacktestRun.Status.COMPLETED,
            ).exists(),
            "The strategy version needs a completed backtest in this workspace.",
        )
        try:
            require_live_version_approval(strategy_version)
        except ValidationError:
            approved = False
        else:
            approved = True
        add(
            "strategy_live_approved",
            approved,
            "The strategy version needs two-person live approval.",
        )
        add(
            "paper_track_record",
            PaperFill.objects.filter(
                order__account__workspace=connection.workspace,
                order__source_link__strategy_version=strategy_version,
            ).exists(),
            "The strategy version needs at least one filled paper trade.",
        )
    ready = all(c["ok"] for c in checks)
    return {
        "connection_id": str(connection.pk),
        "strategy_version_id": (
            str(strategy_version.pk) if strategy_version is not None else None
        ),
        "ready": ready,
        "checks": checks,
    }


def _require_live_link_ready(connection, strategy_version) -> None:
    checks = live_link_readiness(connection, strategy_version)["checks"]
    failed = [check["key"] for check in checks if not check["ok"]]
    if failed:
        raise ValidationError(
            {"detail": "Live readiness check failed: " + ", ".join(failed) + "."}
        )


def strategy_link_performance(link) -> dict:
    """Aggregate filled order activity and realized P&L for one strategy link."""
    orders = list(link.orders.all())
    buy_qty = Decimal("0")
    buy_cost = Decimal("0")
    sell_qty = Decimal("0")
    sell_proceeds = Decimal("0")
    filled_count = 0
    for order in orders:
        if order.status != BrokerOrder.STATUS_FILLED:
            continue
        filled_count += 1
        qty = order.filled_quantity or order.quantity
        price = order.filled_price
        if price is None:
            continue
        if order.side == BrokerOrder.SIDE_BUY:
            buy_qty += qty
            buy_cost += qty * price
        else:
            sell_qty += qty
            sell_proceeds += qty * price
    matched = min(buy_qty, sell_qty)
    avg_buy = (buy_cost / buy_qty) if buy_qty else Decimal("0")
    avg_sell = (sell_proceeds / sell_qty) if sell_qty else Decimal("0")
    realized_pnl = (avg_sell - avg_buy) * matched if matched else Decimal("0")
    return {
        "strategy_link_id": str(link.pk),
        "order_count": len(orders),
        "filled_count": filled_count,
        "buy_quantity": format(buy_qty, "f"),
        "sell_quantity": format(sell_qty, "f"),
        "realized_pnl": format(realized_pnl, "f"),
        "avg_buy_price": format(avg_buy, "f") if buy_qty else None,
        "avg_sell_price": format(avg_sell, "f") if sell_qty else None,
    }


def kill_switch_drill(workspace) -> dict:
    """Read-only drill report for the workspace kill switch."""
    open_orders = BrokerOrder.objects.filter(
        connection__workspace=workspace,
        status__in=[BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED],
    )
    active_connections = BrokerConnection.objects.filter(
        workspace=workspace, is_active=True
    ).count()
    return {
        "workspace_id": str(workspace.pk),
        "currently_paused": bool(workspace.live_trading_paused),
        "active_connections": active_connections,
        "open_order_count": open_orders.count(),
        "would_cancel": open_orders.count(),
        "ready": not workspace.live_trading_paused,
        "detail": (
            "Kill switch is ready to pause live trading."
            if not workspace.live_trading_paused
            else "Kill switch is already paused."
        ),
    }


def resolve_failover_connection(connection) -> "BrokerConnection | None":
    """Return an available failover connection for ``connection``, if any."""
    candidate = connection.failover_connection
    visited = {connection.pk}
    while candidate is not None and candidate.pk not in visited:
        visited.add(candidate.pk)
        if candidate.is_active and not candidate.workspace.live_trading_paused:
            return candidate
        candidate = candidate.failover_connection
    return None


def select_broker_connection(connection) -> "BrokerConnection":
    """Return ``connection`` if usable, otherwise its failover."""
    if connection.is_active and not connection.workspace.live_trading_paused:
        return connection
    failover = resolve_failover_connection(connection)
    if failover is not None:
        return failover
    return connection
