from django.db import migrations, models


def backfill_filled_at(apps, schema_editor):
    """Give every already-filled order a filled_at before the constraint lands.

    Uses the latest fill timestamp when one exists, otherwise the order's
    created_at, so legacy rows satisfy paper_order_filled_at_required.
    """
    PaperOrder = apps.get_model("paper_trading", "PaperOrder")
    PaperFill = apps.get_model("paper_trading", "PaperFill")
    missing = PaperOrder.objects.filter(status="filled", filled_at__isnull=True)
    for order in missing.iterator():
        latest_fill = (
            PaperFill.objects.filter(order=order)
            .order_by("-filled_at")
            .values_list("filled_at", flat=True)
            .first()
        )
        PaperOrder.objects.filter(pk=order.pk).update(
            filled_at=latest_fill or order.created_at
        )


class Migration(migrations.Migration):

    dependencies = [
        ("paper_trading", "0018_paperorder_correlation_id"),
    ]

    operations = [
        migrations.RunPython(backfill_filled_at, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="paperorder",
            constraint=models.CheckConstraint(
                condition=~models.Q(status="filled")
                | models.Q(filled_at__isnull=False),
                name="paper_order_filled_at_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="paperledgerentry",
            constraint=models.CheckConstraint(
                condition=models.Q(balance_after__gte=0),
                name="paper_ledger_non_negative_balance",
            ),
        ),
    ]