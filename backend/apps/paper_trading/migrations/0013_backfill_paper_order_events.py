# Backfill lifecycle events for paper orders created before the event log.

from decimal import Decimal

from django.db import migrations

BACKFILL_REASON = "Backfilled from legacy order state."
ACCEPTANCE_STEPS = (
    ("created", "", "pending"),
    ("validated", "pending", "pending"),
    ("submitted", "pending", "pending"),
    ("acknowledged", "pending", "pending"),
)
TERMINAL_STATUSES = {"filled", "cancelled", "rejected", "expired"}


def _event(order_id, sequence, event_type, from_status, to_status, at, **extra):
    return {
        "order_id": order_id,
        "sequence": sequence,
        "event_type": event_type,
        "from_status": from_status,
        "to_status": to_status,
        "reason": extra.pop("reason", BACKFILL_REASON)[:200],
        "fill_quantity": extra.pop("fill_quantity", None),
        "price": extra.pop("price", None),
        "fee": extra.pop("fee", None),
        "created_at": at,
    }


def backfill_order_events(apps, schema_editor):
    PaperOrder = apps.get_model("paper_trading", "PaperOrder")
    PaperOrderEvent = apps.get_model("paper_trading", "PaperOrderEvent")
    orders = (
        PaperOrder.objects.filter(events__isnull=True)
        .prefetch_related("fills")
        .distinct()
    )
    for order in orders:
        created_at = order.created_at
        rows = []
        sequence = 0
        for event_type, from_status, to_status in ACCEPTANCE_STEPS:
            sequence += 1
            rows.append(
                _event(
                    order.pk,
                    sequence,
                    event_type,
                    from_status,
                    to_status,
                    created_at,
                )
            )
        last_status = "pending"
        filled = Decimal("0")
        quantity = order.quantity
        fills = sorted(order.fills.all(), key=lambda fill: (fill.filled_at, fill.id))
        for fill in fills:
            filled += fill.quantity
            next_status = "filled" if filled >= quantity else "partially_filled"
            event_type = (
                "partially_filled"
                if next_status == "partially_filled"
                else "filled"
            )
            sequence += 1
            rows.append(
                _event(
                    order.pk,
                    sequence,
                    event_type,
                    last_status,
                    next_status,
                    fill.filled_at or created_at,
                    fill_quantity=fill.quantity,
                    price=fill.price,
                    fee=fill.fee,
                )
            )
            last_status = next_status
        if order.status in TERMINAL_STATUSES and last_status != order.status:
            sequence += 1
            reason = (
                order.reject_reason
                if order.status == "rejected" and order.reject_reason
                else BACKFILL_REASON
            )
            rows.append(
                _event(
                    order.pk,
                    sequence,
                    order.status,
                    last_status,
                    order.status,
                    order.updated_at or order.filled_at or created_at,
                    reason=reason,
                )
            )
        if rows:
            PaperOrderEvent.objects.bulk_create(
                [PaperOrderEvent(**row) for row in rows]
            )


class Migration(migrations.Migration):

    dependencies = [
        ("paper_trading", "0012_paperorderevent_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill_order_events, migrations.RunPython.noop),
    ]
