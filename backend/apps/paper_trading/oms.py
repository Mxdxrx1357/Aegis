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

from .models import PaperOrder, PaperOrderEvent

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
    return PaperOrderEvent.objects.create(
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
    order.status = to_status
    if to_status == REJECTED:
        order.reject_reason = (reason or "")[:200]
    elif to_status in {PARTIALLY_FILLED, FILLED}:
        order.reject_reason = ""
    update_fields = {"status", "updated_at", *extra_update_fields}
    if to_status == REJECTED or "reject_reason" in update_fields:
        update_fields.add("reject_reason")
    order.save(update_fields=update_fields)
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
