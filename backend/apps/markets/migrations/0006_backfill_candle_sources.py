# Backfill source labels for candles stored before provenance tracking (0005).

from django.db import migrations

# Frozen copy of apps.markets.provenance.EXCHANGE_SOURCES at this migration.
LEGACY_EXCHANGE_SOURCES = {
    "BINANCE": "binance",
    "KRAKEN": "kraken",
    "STOOQ": "stooq",
    "AEGIS": "aegis",
}


def backfill_legacy_candle_sources(apps, schema_editor):
    """Fill blank candle sources where the exchange maps to one known writer.

    Rows already carrying a source are not touched, and revision numbers stay
    as they are because the OHLCV values do not change.
    """
    Candle = apps.get_model("markets", "Candle")
    Instrument = apps.get_model("markets", "Instrument")
    for exchange, source in LEGACY_EXCHANGE_SOURCES.items():
        instrument_ids = Instrument.objects.filter(
            exchange__iexact=exchange
        ).values_list("pk", flat=True)
        Candle.objects.filter(
            instrument_id__in=instrument_ids,
            source="",
        ).update(source=source)


class Migration(migrations.Migration):

    dependencies = [
        ("markets", "0005_candlerevision_candle_revision_candle_source_and_more"),
    ]

    operations = [
        migrations.RunPython(
            backfill_legacy_candle_sources,
            migrations.RunPython.noop,
        ),
    ]
