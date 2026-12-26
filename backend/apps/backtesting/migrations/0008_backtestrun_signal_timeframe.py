from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("backtesting", "0007_backtestrun_candle_snapshot"),
    ]

    operations = [
        migrations.AddField(
            model_name="backtestrun",
            name="signal_timeframe",
            field=models.CharField(
                blank=True,
                choices=[
                    ("1m", "1 minute"),
                    ("5m", "5 minutes"),
                    ("15m", "15 minutes"),
                    ("30m", "30 minutes"),
                    ("1h", "1 hour"),
                    ("4h", "4 hours"),
                    ("1d", "1 day"),
                    ("1w", "1 week"),
                    ("1mo", "1 month"),
                ],
                default="",
                max_length=4,
            ),
        ),
    ]
