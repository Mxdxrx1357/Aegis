"""Simulated order lifecycle rules.

The paper trading module keeps one mutable status on ``PaperOrder`` for
filtering and API responses. Every status change must go through
``transition_order``, which validates the state machine and appends a
``PaperOrderEvent``. Events are append-only and sequence-numbered per order
so the full lifecycle survives retries and worker restarts.
"""

from django.core.exceptions import ValidationError
from django.db.models import Max
from django.utils import timezone

from .models import (
    ORDER_TRANSITION_FIELDS,
    PaperOrder,
    PaperOrderEvent,
    begin_order_transition,
    end_order_transition,
)

PENDING = PaperOrder.Status.PENDING
PARTIALLY_FILLED = PaperOrder.Status.PARTIALLY_FILLED
FILLED = PaperOrder.Status.FILLED
CANCELLED = PaperOrder.Status.CANCELLED
REJECTED = PaperOrder.Status.REJECTED
EXPIRED = PaperOrder.Status.EXPIRED

ORDER_STATUS_TRANSITIONS = {
    PENDING: frozenset({PARTIALLY_FILLED, FILLED, CANCELLED, REJECTED, EXPIRED}),
    PARTIALLY_FILLED: frozenset({PARTIALLY_FILLED, FILLED, CANCELLED, REJECTED, EXPIRED}),
    FILLED: frozenset(),
    CANCELLED: frozenset(),
    REJECTED: frozenset(),
    EXPIRED: frozenset(),
}

TERMINAL_STATUSES = frozenset({FILLED, CANCELLED, REJECTED, EXPIRED})

EVENT_FOR_STATUS = {
    PARTIALLY_FILLED: PaperOrderEvent.EventType.PARTIALLY_FILLED,
    FILLED: PaperOrderEvent.EventType.FILLED,
    CANCELLED: PaperOrderEvent.EventType.CANCELLED,
    REJECTED: PaperOrderEvent.EventType.REJECTED,
    EXPIRED: PaperOrderEvent.EventType.EXPIRED,
}


def can_transition(current_status: str, new_status: str) -> bool:
    """Return whether an order may move from current_status to new_status."""
    return new_status in ORDER_STATUS_TRANSITIONS.get(current_status, frozenset())


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATUSES


def record_order_event(
    order: PaperOrder,
    event_type: str,
    *,
    from_status: str = "",
    to_status: str = "",
    reason: str = "",
    fill_quantity=None,
    price=None,
    fee=None,
    at=None,
) -> PaperOrderEvent:
    """Append the next lifecycle event for an order."""
    if event_type not in PaperOrderEvent.EventType.values:
        raise ValueError(f"Unknown paper order event type: {event_type}.")
    last_sequence = (
        PaperOrderEvent.objects.filter(order=order).aggregate(
            last=Max("sequence")
        )["last"]
        or 0
    )
    event = PaperOrderEvent.objects.create(
        order=order,
        sequence=last_sequence + 1,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        reason=(reason or "")[:200],
        fill_quantity=fill_quantity,
        price=price,
        fee=fee,
        created_at=at or timezone.now(),
    )
    _record_order_journal_event(order, event)
    return event


def _record_order_journal_event(order: PaperOrder, event: PaperOrderEvent) -> None:
    """Mirror one lifecycle event into the unified journal (idempotent)."""
    from apps.journal.services import record_event

    account = order.account
    record_event(
        event_type=f"order.{event.event_type}",
        source="paper_trading",
        event_key=f"order:{order.id}:event:{event.sequence}",
        occurred_at=event.created_at,
        correlation_id=order.correlation_id,
        aggregate_type="paper_order",
        aggregate_id=str(order.id),
        workspace_id=account.workspace_id if account is not None else None,
        payload={
            "order_id": str(order.id),
            "account_id": str(order.account_id),
            "instrument_id": str(order.instrument_id),
            "side": order.side,
            "order_type": order.order_type,
            "quantity": order.quantity,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "reason": event.reason,
            "fill_quantity": event.fill_quantity,
            "price": event.price,
            "fee": event.fee,
            "sequence": event.sequence,
            "source_link_id": (
                str(order.source_link_id) if order.source_link_id else None
            ),
            "source_candle_at": order.source_candle_at,
            "client_order_id": order.client_order_id,
        },
    )


def open_order_lifecycle(order: PaperOrder, *, at=None) -> list[PaperOrderEvent]:
    """Record the simulated created -> acknowledged acceptance steps."""
    timestamp = at or timezone.now()
    steps = [
        (PaperOrderEvent.EventType.CREATED, "", PENDING),
        (PaperOrderEvent.EventType.VALIDATED, PENDING, PENDING),
        (PaperOrderEvent.EventType.SUBMITTED, PENDING, PENDING),
        (PaperOrderEvent.EventType.ACKNOWLEDGED, PENDING, PENDING),
    ]
    return [
        record_order_event(
            order,
            event_type,
            from_status=from_status,
            to_status=to_status,
            at=timestamp,
        )
        for event_type, from_status, to_status in steps
    ]


def transition_order(
    order: PaperOrder,
    to_status: str,
    *,
    event_type: str | None = None,
    reason: str = "",
    fill_quantity=None,
    price=None,
    fee=None,
    at=None,
    extra_update_fields=(),
) -> PaperOrderEvent:
    """Validate and persist one status transition plus its lifecycle event."""
    current_status = order.status
    if not can_transition(current_status, to_status):
        raise ValidationError(
            {
                "status": (
                    f"Cannot change order status from {current_status} to {to_status}."
                )
            }
        )
    resolved_event = event_type or EVENT_FOR_STATUS.get(to_status)
    if resolved_event is None:
        raise ValueError(f"No lifecycle event is defined for status {to_status}.")
    timestamp = at or timezone.now()
    update_fields = {"status", "updated_at", *extra_update_fields}
    if to_status == REJECTED or "reject_reason" in extra_update_fields:
        update_fields.add("reject_reason")
    if to_status in {PARTIALLY_FILLED, FILLED} and order.filled_at is None:
        # The first fill-phase transition stamps the fill time, so a filled
        # order can never be persisted without one (paper_order_filled_at_required).
        order.filled_at = timestamp
        update_fields.add("filled_at")
    unexpected = update_fields - ORDER_TRANSITION_FIELDS
    if unexpected:
        raise ValueError(
            "transition_order cannot update order fields outside the OMS "
            f"state: {sorted(unexpected)}."
        )
    order.status = to_status
    if to_status == REJECTED:
        order.reject_reason = (reason or "")[:200]
    elif to_status in {PARTIALLY_FILLED, FILLED}:
        order.reject_reason = ""
    token = begin_order_transition(order)
    try:
        order.save(update_fields=update_fields)
    finally:
        end_order_transition(token)
    return record_order_event(
        order,
        resolved_event,
        from_status=current_status,
        to_status=to_status,
        reason=reason,
        fill_quantity=fill_quantity,
        price=price,
        fee=fee,
        at=timestamp,
    )
