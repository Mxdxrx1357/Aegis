"""Tests for labeling and backfilling legacy blank candle sources."""

import importlib
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import StringIO

from django.apps import apps as global_apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.markets.models import Candle, CandleRevision, Instrument
from apps.markets.provenance import AEGIS_SOURCE, EXCHANGE_SOURCES, SEED_SOURCE, source_for_exchange
from apps.markets.replay import replay_candles

BACKFILL_MIGRATION = importlib.import_module(
    "apps.markets.migrations.0006_backfill_candle_sources"
)


def utc(year, month, day, hour=0):
    return datetime(year, month, day, hour, tzinfo=dt_timezone.utc)


def make_instrument(**overrides):
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


def make_candle(instrument, timestamp, source="", revision=1):
    return Candle.objects.create(
        instrument=instrument,
        timeframe=Candle.Timeframe.H1,
        timestamp=timestamp,
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("95"),
        close=Decimal("105"),
        volume=Decimal("12.5"),
        source=source,
        revision=revision,
    )


class SourceForExchangeTests(TestCase):
    def test_known_exchanges_map_to_one_writer(self):
        self.assertEqual(source_for_exchange("BINANCE"), "binance")
        self.assertEqual(source_for_exchange(" binance "), "binance")
        self.assertEqual(source_for_exchange("KRAKEN"), "kraken")
        self.assertEqual(source_for_exchange("STOOQ"), "stooq")
        self.assertEqual(source_for_exchange("AEGIS"), "aegis")

    def test_unknown_or_missing_exchange_stays_blank(self):
        self.assertEqual(source_for_exchange("NASDAQ"), "")
        self.assertEqual(source_for_exchange(""), "")
        self.assertEqual(source_for_exchange(None), "")
        self.assertEqual(AEGIS_SOURCE, EXCHANGE_SOURCES["AEGIS"])


class BackfillCommandTests(TestCase):
    def setUp(self):
        self.binance = make_instrument()
        self.kraken = make_instrument(symbol="ETHUSD", exchange="KRAKEN")
        self.stooq = make_instrument(
            symbol="AAPL", exchange="STOOQ", market=Instrument.Market.EQUITY
        )
        self.aegis = make_instrument(symbol="SANDBOX", exchange="AEGIS")
        self.nasdaq = make_instrument(
            symbol="MSFT", exchange="NASDAQ", market=Instrument.Market.EQUITY
        )
        self.bars = {
            "binance": make_candle(self.binance, utc(2025, 1, 1, 0), revision=2),
            "kraken": make_candle(self.kraken, utc(2025, 1, 1, 0)),
            "stooq": make_candle(self.stooq, utc(2025, 1, 1, 0)),
            "aegis": make_candle(self.aegis, utc(2025, 1, 1, 0)),
            "nasdaq": make_candle(self.nasdaq, utc(2025, 1, 1, 0)),
        }

    def run_backfill(self, *args):
        out = StringIO()
        call_command("backfill_candle_sources", *args, stdout=out)
        return out.getvalue()

    def test_backfills_known_exchanges_and_leaves_others_blank(self):
        output = self.run_backfill()

        for label in ("binance", "kraken", "stooq", "aegis"):
            self.bars[label].refresh_from_db()
            self.assertEqual(self.bars[label].source, label)
        self.bars["nasdaq"].refresh_from_db()
        self.assertEqual(self.bars["nasdaq"].source, "")
        self.assertIn("BINANCE -> binance: 1 candle(s)", output)
        self.assertIn("Left blank (unknown writer): 1 candle(s)", output)

    def test_revision_and_existing_sources_are_untouched(self):
        keep = make_candle(self.binance, utc(2025, 1, 1, 1), source="csv", revision=3)
        self.run_backfill()

        self.bars["binance"].refresh_from_db()
        self.assertEqual(self.bars["binance"].revision, 2)
        keep.refresh_from_db()
        self.assertEqual(keep.source, "csv")
        self.assertEqual(keep.revision, 3)
        self.assertFalse(CandleRevision.objects.exists())

    def test_backfilled_rows_are_selectable_by_replay_source_filter(self):
        self.assertEqual(replay_candles(self.binance, "1h", source="binance").bars, [])
        self.run_backfill()

        result = replay_candles(self.binance, "1h", source="binance")
        self.assertEqual(len(result.bars), 1)
        self.assertEqual(result.bars[0]["source"], "binance")
        out = StringIO()
        call_command(
            "replay_market_data",
            "--instrument",
            "BINANCE:BTCUSDT",
            "--timeframe",
            "1h",
            "--source",
            "binance",
            "--format",
            "jsonl",
            stdout=out,
        )
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["source"], "binance")

    def test_dry_run_and_exchange_filter(self):
        output = self.run_backfill("--dry-run")
        self.assertIn("Would update 4 candle(s).", output)
        self.assertEqual(Candle.objects.filter(source="").count(), 5)

        output = self.run_backfill("--exchange", "binance")
        self.assertIn("Updated 1 candle(s).", output)
        self.assertEqual(Candle.objects.get(pk=self.bars["binance"].pk).source, "binance")
        self.assertEqual(Candle.objects.get(pk=self.bars["kraken"].pk).source, "")

        with self.assertRaises(CommandError):
            self.run_backfill("--exchange", "NASDAQ")

    def test_second_run_is_a_no_op(self):
        self.run_backfill()
        output = self.run_backfill()
        self.assertIn("Updated 0 candle(s).", output)


class LegacyMigrationTests(TestCase):
    def test_migration_backfills_blank_sources_only(self):
        binance = make_instrument()
        nasdaq = make_instrument(
            symbol="MSFT", exchange="NASDAQ", market=Instrument.Market.EQUITY
        )
        legacy = make_candle(binance, utc(2025, 1, 1, 0), revision=4)
        labeled = make_candle(binance, utc(2025, 1, 1, 1), source="kraken")
        unknown = make_candle(nasdaq, utc(2025, 1, 1, 0))

        BACKFILL_MIGRATION.backfill_legacy_candle_sources(global_apps, None)
        # Running the migration function again is harmless.
        BACKFILL_MIGRATION.backfill_legacy_candle_sources(global_apps, None)

        legacy.refresh_from_db()
        labeled.refresh_from_db()
        unknown.refresh_from_db()
        self.assertEqual(legacy.source, "binance")
        self.assertEqual(legacy.revision, 4)
        self.assertEqual(labeled.source, "kraken")
        self.assertEqual(unknown.source, "")
        self.assertFalse(CandleRevision.objects.exists())


class SyntheticSourceLabelTests(TestCase):
    def test_seed_demo_labels_generated_candles(self):
        call_command("seed_demo", "--synthetic", stdout=StringIO())
        sources = set(
            Candle.objects.filter(instrument__symbol="BTCUSDT").values_list(
                "source", flat=True
            )
        )
        self.assertEqual(sources, {SEED_SOURCE})
        self.assertEqual(SEED_SOURCE, "seed")
