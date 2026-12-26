import uuid

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("workspaces", "0018_remove_alertdelivery_alert_delivery_valid_channel_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="WorkspaceBilling",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("stripe_customer_id", models.CharField(blank=True, default="", max_length=120)),
                ("stripe_subscription_id", models.CharField(blank=True, default="", max_length=120)),
                ("plan", models.CharField(choices=[("free", "Free"), ("pro", "Pro"), ("enterprise", "Enterprise")], default="free", max_length=20)),
                ("status", models.CharField(blank=True, default="", max_length=40)),
                ("current_period_end", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("workspace", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="billing", to="workspaces.workspace")),
            ],
        ),
    ]
