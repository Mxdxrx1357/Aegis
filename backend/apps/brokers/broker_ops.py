"""Connection updates, incidents, monitoring and reconciliation."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.workspaces.models import Alert
from apps.workspaces.services import raise_alert, resolve_alerts

from .adapters import BrokerError, get_adapter
from .models import (
    BrokerConnection,
    BrokerIncident,
    BrokerOrder,
    BrokerReconciliationReport,
)
from .notifications import notify_broker_changed
from .order_checks import resolve_broker_symbol
from .services import _audit, _position_quantity, place_broker_order


def update_broker_connection(
    connection: BrokerConnection, data: dict, actor=None
) -> BrokerConnection:
    """Update the connection name or symbol map. Credentials are not changed."""
    fields = []
    if "name" in data:
        name = str(data["name"]).strip()
        if not name:
            raise ValidationError({"name": "Connection name cannot be empty."})
        if (
            BrokerConnection.objects.filter(
                workspace=connection.workspace, name=name, is_active=True
            )
            .exclude(pk=connection.pk)
            .exists()
        ):
            raise ValidationError({"name": "An active connection with this name exists."})
        connection.name = name
        fields.append("name")
    if "symbol_map" in data:
        mapping = data["symbol_map"] or {}
        if not isinstance(mapping, dict):
            raise ValidationError({"symbol_map": "Symbol map must be a JSON object."})
        clean = {}
        for key, value in mapping.items():
            key_text = str(key).strip().upper()
            value_text = str(value).strip().upper()
            if key_text and value_text:
                clean[key_text] = value_text
        connection.symbol_map = clean
        fields.append("symbol_map")
    if fields:
        connection.save(update_fields=[*fields, "updated_at"])
        _audit(
            connection,
            "broker.connection_updated",
            actor,
            {"fields": fields},
        )
        notify_broker_changed(connection.pk)
    return connection


# --- Incidents, monitoring and reconciliation -------------------------------

def _open_incident(connection, kind, summary, detail="", metadata=None):
    now = timezone.now()
    existing = BrokerIncident.objects.filter(
        connection=connection,
        kind=kind,
        status__in=[BrokerIncident.STATUS_OPEN, BrokerIncident.STATUS_ACKNOWLEDGED],
    ).first()
    if existing is not None:
        existing.last_seen_at = now
        existing.detail = detail or existing.detail
        existing.summary = summary[:250]
        existing.save(update_fields=["last_seen_at", "detail", "summary"])
        return existing
    return BrokerIncident.objects.create(
        connection=connection,
        kind=kind,
        summary=summary[:250],
        detail=detail or "",
        metadata=metadata or {},
        last_seen_at=now,
    )


def _resolve_incidents(connection, kind=None, actor=None):
    queryset = BrokerIncident.objects.filter(
        connection=connection,
        status__in=[BrokerIncident.STATUS_OPEN, BrokerIncident.STATUS_ACKNOWLEDGED],
    )
    if kind:
        queryset = queryset.filter(kind=kind)
    now = timezone.now()
    return queryset.update(
        status=BrokerIncident.STATUS_RESOLVED,
        resolved_by=actor,
        resolved_at=now,
    )


def open_connection_incident(connection, summary, detail):
    """Open a connection incident and a workspace alert."""
    _open_incident(connection, BrokerIncident.KIND_CONNECTION_ERROR, summary, detail)
    try:
        raise_alert(
            workspace=connection.workspace,
            kind=Alert.Kind.BROKER_HEALTH,
            summary=summary[:200],
            detail=detail or "",
            source_type="broker_connection",
            source_id=str(connection.pk),
        )
    except Exception:  # noqa: BLE001 - alert storage must not hide the check error.
        pass


def acknowledge_incident(incident: BrokerIncident, actor=None) -> BrokerIncident:
    if incident.status == BrokerIncident.STATUS_OPEN:
        incident.status = BrokerIncident.STATUS_ACKNOWLEDGED
        incident.acknowledged_by = actor
        incident.acknowledged_at = timezone.now()
        incident.save(update_fields=["status", "acknowledged_by", "acknowledged_at"])
        _audit(
            incident.connection,
            "broker.incident_acknowledged",
            actor,
            {"incident_id": str(incident.id), "kind": incident.kind},
        )
        notify_broker_changed(incident.connection_id)
    return incident


def resolve_incident(incident: BrokerIncident, actor=None) -> BrokerIncident:
    if incident.status != BrokerIncident.STATUS_RESOLVED:
        incident.status = BrokerIncident.STATUS_RESOLVED
        incident.resolved_by = actor
        incident.resolved_at = timezone.now()
        incident.save(update_fields=["status", "resolved_by", "resolved_at"])
        _audit(
            incident.connection,
            "broker.incident_resolved",
            actor,
            {"incident_id": str(incident.id), "kind": incident.kind},
        )
        notify_broker_changed(incident.connection_id)
    return incident


def monitor_broker_connections() -> dict:
    """Check all active connections and raise alerts for failures."""
    from .services import verify_broker_connection

    results = {"checked": 0, "ok": 0, "failed": 0}
    for connection in BrokerConnection.objects.filter(is_active=True).select_related(
        "workspace"
    ):
        results["checked"] += 1
        try:
            verify_broker_connection(connection, actor=None)
        except ValidationError:
            results["failed"] += 1
            raise_alert(
                workspace=connection.workspace,
                kind=Alert.Kind.BROKER_HEALTH,
                summary=f"Broker connection failed: {connection.name}",
                detail=connection.last_error or "Connection check failed.",
                source_type="broker_connection",
                source_id=str(connection.pk),
            )
        else:
            results["ok"] += 1
    return results


def _as_decimal(value, default=Decimal("0")) -> Decimal:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def _apply_broker_order_result(order, result, actor=None, now=None) -> bool:
    """Store a broker order status change. Return True when a field changed."""
    now = now or timezone.now()
    previous = {
        "status": order.status,
        "filled_quantity": order.filled_quantity or Decimal("0"),
        "filled_price": order.filled_price,
    }
    status = str(result.get("status") or order.status)
    if status not in dict(BrokerOrder.STATUS_CHOICES):
        status = order.status
    if order.status in {
        BrokerOrder.STATUS_FILLED,
        BrokerOrder.STATUS_CANCELED,
        BrokerOrder.STATUS_REJECTED,
    }:
        return False
    filled_quantity = _as_decimal(result.get("filled_quantity"))
    if status == BrokerOrder.STATUS_SUBMITTED and filled_quantity < previous["filled_quantity"]:
        filled_quantity = previous["filled_quantity"]
    filled_price = result.get("filled_price")
    if filled_price not in (None, ""):
        filled_price = _as_decimal(filled_price)
    else:
        filled_price = order.filled_price
    order.status = status
    order.filled_quantity = filled_quantity
    order.filled_price = filled_price
    fields = ["status", "filled_quantity", "filled_price", "updated_at"]
    if status == BrokerOrder.STATUS_FILLED and order.filled_at is None:
        order.filled_at = now
        fields.append("filled_at")
    if status == BrokerOrder.STATUS_CANCELED and order.canceled_at is None:
        order.canceled_at = now
        fields.append("canceled_at")
    changed = (
        status != previous["status"]
        or filled_quantity != previous["filled_quantity"]
        or filled_price != previous["filled_price"]
    )
    if not changed:
        return False
    order.save(update_fields=fields)
    _audit(
        order.connection,
        "broker.order_synced",
        actor,
        {
            "order_id": str(order.id),
            "symbol": order.symbol,
            "previous_status": previous["status"],
            "status": order.status,
            "filled_quantity": format(order.filled_quantity, "f"),
            "filled_price": (
                format(order.filled_price, "f") if order.filled_price is not None else None
            ),
        },
    )
    notify_broker_changed(order.connection_id)
    return True


def _sync_connection_open_orders(connection, adapter, actor=None) -> dict:
    stats = {"checked": 0, "updated": 0, "errors": 0}
    orders = list(
        connection.orders.filter(
            status__in=[BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED]
        ).exclude(broker_order_id="")
    )
    for order in orders:
        stats["checked"] += 1
        try:
            result = adapter.get_order(
                order.broker_order_id,
                symbol=order.broker_symbol or order.symbol,
            )
        except BrokerError:
            stats["errors"] += 1
            continue
        if _apply_broker_order_result(order, result, actor=actor):
            stats["updated"] += 1
    return stats


def sync_broker_orders(connection: BrokerConnection, actor=None) -> dict:
    """Refresh open local orders from the broker and store fills and cancels."""
    try:
        adapter = get_adapter(connection)
    except BrokerError:
        return {"checked": 0, "updated": 0, "errors": 1}
    return _sync_connection_open_orders(connection, adapter, actor=actor)


def sync_broker_connections() -> dict:
    totals = {"checked": 0, "updated": 0, "errors": 0}
    for connection in BrokerConnection.objects.filter(is_active=True):
        stats = sync_broker_orders(connection)
        for key in totals:
            totals[key] += stats.get(key, 0)
    return totals


def reconcile_broker_connection(
    connection: BrokerConnection, actor=None, *, auto_fix: bool = False, dry_run: bool = False
) -> BrokerReconciliationReport:
    """Sync open orders, compare broker positions and store a report.

    With ``auto_fix=True``, stale submitted orders are canceled at the broker
    and orders without a broker id are closed locally.
    """
    try:
        adapter = get_adapter(connection)
        order_sync = _sync_connection_open_orders(connection, adapter, actor=actor)
        account = adapter.get_account()
        positions = adapter.list_positions()
    except BrokerError as exc:
        report = BrokerReconciliationReport.objects.create(
            connection=connection,
            status=BrokerReconciliationReport.STATUS_ERROR,
            error=str(exc),
            created_by=actor,
        )
        if not dry_run:
            _open_incident(
                connection,
                BrokerIncident.KIND_RECONCILIATION_MISMATCH,
                f"Reconciliation failed for {connection.name}",
                str(exc),
                {"report_id": str(report.id)},
            )
            raise_alert(
                workspace=connection.workspace,
                kind=Alert.Kind.BROKER_RECONCILIATION,
                summary=f"Reconciliation failed: {connection.name}",
                detail=str(exc),
                source_type="broker_connection",
                source_id=str(connection.pk),
            )
        _audit(connection, "broker.reconciliation_run", actor, {"status": "error"})
        return report

    local: dict[str, Decimal] = {}
    for order in connection.orders.filter(status=BrokerOrder.STATUS_FILLED):
        symbol = (order.broker_symbol or order.symbol).upper()
        amount = order.filled_quantity or Decimal("0")
        local[symbol] = local.get(symbol, Decimal("0")) + (
            amount if order.side == BrokerOrder.SIDE_BUY else -amount
        )

    from django.utils import timezone as _tz

    now = _tz.now()
    cutoff = now - timedelta(minutes=5)
    stale_qs = connection.orders.filter(
        status=BrokerOrder.STATUS_SUBMITTED, submitted_at__lt=cutoff
    )
    missing_id_qs = connection.orders.filter(
        status__in=[BrokerOrder.STATUS_SUBMITTED, BrokerOrder.STATUS_FILLED],
        broker_order_id="",
    )
    auto_fixed = 0
    if auto_fix and not dry_run:
        for order in stale_qs.exclude(broker_order_id=""):
            try:
                adapter.cancel_order(
                    order.broker_order_id,
                    symbol=order.broker_symbol or order.symbol,
                )
            except BrokerError:
                continue
            order.status = BrokerOrder.STATUS_CANCELED
            order.canceled_at = now
            order.save(update_fields=["status", "canceled_at", "updated_at"])
            auto_fixed += 1
        for order in connection.orders.filter(
            status=BrokerOrder.STATUS_SUBMITTED, broker_order_id=""
        ):
            order.status = BrokerOrder.STATUS_CANCELED
            order.canceled_at = now
            order.save(update_fields=["status", "canceled_at", "updated_at"])
            auto_fixed += 1
    if auto_fixed:
        notify_broker_changed(connection.pk)
    stale_submitted = stale_qs.exclude(status=BrokerOrder.STATUS_CANCELED).count()
    missing_broker_id = missing_id_qs.count()
    remote: dict[str, Decimal] = {}
    for row in positions:
        symbol = str(row.get("symbol", "")).upper()
        if not symbol:
            continue
        try:
            remote[symbol] = remote.get(symbol, Decimal("0")) + Decimal(
                str(row.get("qty", "0"))
            )
        except (InvalidOperation, ValueError):
            continue
    rows = []
    mismatches = []
    for symbol in sorted(set(local) | set(remote)):
        local_qty = local.get(symbol, Decimal("0"))
        remote_qty = remote.get(symbol, Decimal("0"))
        difference = local_qty - remote_qty
        row = {
            "symbol": symbol,
            "local_qty": format(local_qty.normalize(), "f"),
            "broker_qty": format(remote_qty.normalize(), "f"),
            "difference": format(difference.normalize(), "f"),
        }
        rows.append(row)
        if abs(difference) > Decimal("0.00000001"):
            mismatches.append(row)
    status = (
        BrokerReconciliationReport.STATUS_MISMATCH
        if mismatches
        else BrokerReconciliationReport.STATUS_OK
    )
    report = BrokerReconciliationReport.objects.create(
        connection=connection,
        status=status,
        mismatch_count=len(mismatches),
        summary={
            "account": account,
            "positions": rows,
            "orders_synced": order_sync,
            "open_orders": connection.orders.filter(
                status__in=[BrokerOrder.STATUS_PENDING, BrokerOrder.STATUS_SUBMITTED]
            ).count(),
            "filled_orders": connection.orders.filter(
                status=BrokerOrder.STATUS_FILLED
            ).count(),
            "stale_submitted": stale_submitted,
            "missing_broker_id": missing_broker_id,
            "auto_fixed": auto_fixed,
            "remote_cash": account.get("cash") if isinstance(account, dict) else None,
            "issues": [
                issue
                for issue in (
                    ("stale_submitted_orders" if stale_submitted else ""),
                    ("missing_broker_order_id" if missing_broker_id else ""),
                )
                if issue
            ],
        },
        created_by=actor,
    )
    if not dry_run:
        if mismatches:
            _open_incident(
                connection,
                BrokerIncident.KIND_RECONCILIATION_MISMATCH,
                f"Reconciliation mismatch on {connection.name}",
                f"{len(mismatches)} symbol(s) differ between local orders and the broker.",
                {"report_id": str(report.id), "symbols": [row["symbol"] for row in mismatches]},
            )
            raise_alert(
                workspace=connection.workspace,
                kind=Alert.Kind.BROKER_RECONCILIATION,
                summary=f"Reconciliation mismatch: {connection.name}",
                detail=f"{len(mismatches)} symbol(s) differ between local orders and the broker.",
                source_type="broker_connection",
                source_id=str(connection.pk),
            )
        else:
            resolve_alerts(
                workspace=connection.workspace,
                source_type="broker_connection",
                source_id=str(connection.pk),
                kind=Alert.Kind.BROKER_RECONCILIATION,
            )
            _resolve_incidents(connection, BrokerIncident.KIND_RECONCILIATION_MISMATCH)
    _audit(
        connection,
        "broker.reconciliation_run",
        actor,
        {"status": status, "mismatches": len(mismatches)},
    )
    return report


def reconcile_broker_connections() -> dict:
    results = {"checked": 0, "ok": 0, "mismatch": 0, "error": 0, "auto_fixed": 0}
    for connection in BrokerConnection.objects.filter(is_active=True).select_related(
        "workspace"
    ):
        try:
            report = reconcile_broker_connection(connection, auto_fix=True)
        except Exception as exc:  # noqa: BLE001 - keep one bad connection from stopping the run.
            results["error"] += 1
            results["checked"] += 1
            from .models import BrokerIncident

            _open_incident(
                connection,
                BrokerIncident.KIND_RECONCILIATION_MISMATCH,
                f"Reconciliation failed for {connection.name}",
                str(exc),
            )
            continue
        results["auto_fixed"] += (report.summary or {}).get("auto_fixed", 0)
        results["checked"] += 1
        results[report.status] = results.get(report.status, 0) + 1
        if report.status == "mismatch":
            raise_alert(
                workspace=connection.workspace,
                kind=Alert.Kind.BROKER_RECONCILIATION,
                summary=(
                    f"Broker reconciliation mismatch on {connection.name}"
                )[:200],
                detail="Broker positions or orders differ from paper records.",
                source_type="broker_connection",
                source_id=str(connection.id),
            )
        else:
            resolve_alerts(
                workspace=connection.workspace,
                source_type="broker_connection",
                source_id=str(connection.id),
                kind=Alert.Kind.BROKER_RECONCILIATION,
            )
    return results


# --- Target position helper for routed strategy links -----------------------


def execute_target_position_order(
    *,
    connection: BrokerConnection,
    instrument,
    target_quantity,
    strategy_link=None,
    actor=None,
    max_order_value=None,
    max_position_value=None,
) -> BrokerOrder | None:
    """Send a market order so the broker position matches ``target_quantity``."""
    _audit(
        connection,
        "broker.strategy_link_execution",
        actor,
        {
            "symbol": instrument.symbol,
            "target_quantity": str(target_quantity),
            "automated": True,
        },
    )
    broker_symbol = resolve_broker_symbol(connection, instrument.symbol)
    held = _position_quantity(connection, broker_symbol)
    target = Decimal(target_quantity)
    # Per-strategy risk limits, when supplied by the caller.
    price = None
    try:
        from apps.markets.models import Candle

        candle = Candle.objects.filter(instrument=instrument).order_by("-timestamp").first()
        price = candle.close if candle is not None else None
    except Exception:  # noqa: BLE001
        price = None
    if target > held:
        quantity = target - held
        from apps.risk import check_strategy_link_risk_limits

        check_strategy_link_risk_limits(
            max_order_value=max_order_value,
            max_position_value=max_position_value,
            quantity=quantity,
            side="buy",
            price=price,
            current_quantity=held,
        )
        return place_broker_order(
            connection=connection,
            instrument=instrument,
            symbol=instrument.symbol,
            strategy_link=strategy_link,
            side=BrokerOrder.SIDE_BUY,
            order_type=BrokerOrder.TYPE_MARKET,
            quantity=quantity,
            actor=actor,
            confirm=True,
        )
    if target < held:
        quantity = held - target
        from apps.risk import check_strategy_link_risk_limits

        check_strategy_link_risk_limits(
            max_order_value=max_order_value,
            max_position_value=max_position_value,
            quantity=quantity,
            side="sell",
            price=price,
            current_quantity=held,
        )
        return place_broker_order(
            connection=connection,
            instrument=instrument,
            symbol=instrument.symbol,
            strategy_link=strategy_link,
            side=BrokerOrder.SIDE_SELL,
            order_type=BrokerOrder.TYPE_MARKET,
            quantity=quantity,
            actor=actor,
            confirm=True,
        )
    return None


def evaluate_broker_credential_rotation(*, max_age_days: int = 90) -> int:
    """Raise alerts for broker connections whose credentials are older than max_age_days."""
    cutoff = timezone.now() - timedelta(days=max_age_days)
    raised = 0
    for connection in BrokerConnection.objects.filter(
        is_active=True, created_at__lt=cutoff
    ).select_related("workspace"):
        raise_alert(
            workspace=connection.workspace,
            kind=Alert.Kind.BROKER_HEALTH,
            summary=f"Broker connection {connection.name} credentials are older than {max_age_days} days.",
            detail="Rotate the broker credentials for this connection.",
            source_type="broker_connection",
            source_id=str(connection.id),
        )
        raised += 1
    return raised
