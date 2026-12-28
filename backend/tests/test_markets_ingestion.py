"""Tests for candle validation and ingestion."""

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase

from apps.markets.ingestion import (
    CandleCSVAdapter,
    CandleRecord,
    floor_to_timeframe,
    ingest_candles,
    ingest_from_adapter,
    is_aligned,
    validate_record,
)
from apps.markets.models import Candle, Instrument


def utc(year, month, day, hour=0, minute=0, second=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=dt_timezone.utc)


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


def make_record(timestamp=None, **overrides):
    data = {
        "timestamp": timestamp or utc(2025, 1, 1, 12),
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("12.5"),
    }
    data.update(overrides)
    return CandleRecord(**data)


class AlignmentTests(TestCase):
    def test_aligned_timestamps(self):
        self.assertTrue(is_aligned(utc(2025, 1, 1, 12), "1h"))
        self.assertTrue(is_aligned(utc(2025, 1, 1, 12, 15), "15m"))
        self.assertTrue(is_aligned(utc(2025, 1, 1, 0), "1d"))
        # 2025-01-06 is a Monday.
        self.assertTrue(is_aligned(utc(2025, 1, 6, 0), "1w"))
        self.assertTrue(is_aligned(utc(2025, 1, 1, 0), "1mo"))

    def test_unaligned_timestamps(self):
        self.assertFalse(is_aligned(utc(2025, 1, 1, 12, 30), "1h"))
        self.assertFalse(is_aligned(datetime(2025, 1, 1, 0, 0, 30, tzinfo=dt_timezone.utc), "1d"))
        self.assertFalse(is_aligned(utc(2025, 1, 1, 12, 0, 1), "1m"))
        self.assertFalse(is_aligned(utc(2025, 1, 1, 1), "1d"))
        # Tuesday is not the start of a week bar.
        self.assertFalse(is_aligned(utc(2025, 1, 7, 0), "1w"))
        # Day 2 is not the start of a month bar.
        self.assertFalse(is_aligned(utc(2025, 1, 2, 0), "1mo"))

    def test_naive_timestamp_is_not_aligned(self):
        self.assertFalse(is_aligned(datetime(2025, 1, 1, 12), "1h"))


class FloorToTimeframeTests(TestCase):
    def test_floors_to_bar_grid(self):
        self.assertEqual(
            floor_to_timeframe(utc(2025, 1, 1, 12, 34, 56), "1h"), utc(2025, 1, 1, 12)
        )
        self.assertEqual(
            floor_to_timeframe(utc(2025, 1, 1, 12, 34), "15m"), utc(2025, 1, 1, 12, 30)
        )
        self.assertEqual(floor_to_timeframe(utc(2025, 1, 1, 12, 34), "1d"), utc(2025, 1, 1))
        # 2025-01-08 is a Wednesday. The week bar starts on Monday 2025-01-06.
        self.assertEqual(floor_to_timeframe(utc(2025, 1, 8, 12), "1w"), utc(2025, 1, 6))
        self.assertEqual(floor_to_timeframe(utc(2025, 1, 15, 12), "1mo"), utc(2025, 1, 1))

    def test_grid_timestamps_do_not_change(self):
        self.assertEqual(floor_to_timeframe(utc(2025, 1, 1, 12), "1h"), utc(2025, 1, 1, 12))

    def test_naive_timestamp_raises(self):
        with self.assertRaises(ValueError):
            floor_to_timeframe(datetime(2025, 1, 1, 12), "1h")

    def test_unknown_timeframe_raises(self):
        with self.assertRaises(ValueError):
            floor_to_timeframe(utc(2025, 1, 1, 12), "2h")


class ValidateRecordTests(TestCase):
    def test_valid_record_has_no_error(self):
        self.assertIsNone(validate_record(make_record(), "1h"))

    def test_naive_timestamp_is_rejected(self):
        record = make_record(timestamp=datetime(2025, 1, 1, 12))
        self.assertIn("timezone", validate_record(record, "1h"))

    def test_unaligned_timestamp_is_rejected(self):
        record = make_record(timestamp=utc(2025, 1, 1, 12, 7))
        self.assertIn("aligned", validate_record(record, "1h"))

    def test_inconsistent_high_and_low_are_rejected(self):
        self.assertIn("high", validate_record(make_record(high=Decimal("101")), "1h"))
        self.assertIn("low", validate_record(make_record(low=Decimal("104")), "1h"))

    def test_non_positive_prices_are_rejected(self):
        record = make_record(open=Decimal("0"), high=Decimal("10"), low=Decimal("0"))
        self.assertIn("open", validate_record(record, "1h"))

    def test_negative_volume_is_rejected(self):
        record = make_record(volume=Decimal("-1"))
        self.assertIn("volume", validate_record(record, "1h"))

    def test_float_values_are_rejected(self):
        record = make_record(open=100.5)
        self.assertIn("Decimal", validate_record(record, "1h"))


class IngestCandlesTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def test_ingest_inserts_new_candles(self):
        records = [
            make_record(timestamp=utc(2025, 1, 1, 12)),
            make_record(timestamp=utc(2025, 1, 1, 13), close=Decimal("108")),
        ]

        result = ingest_candles(instrument=self.instrument, timeframe="1h", records=records)

        self.assertEqual(result.inserted, 2)
        self.assertEqual(result.updated, 0)
        self.assertEqual(result.rejected, [])
        self.assertEqual(Candle.objects.filter(instrument=self.instrument).count(), 2)
        candle = Candle.objects.get(instrument=self.instrument, timestamp=utc(2025, 1, 1, 13))
        self.assertEqual(candle.close, Decimal("108"))
        self.assertIsInstance(candle.close, Decimal)

    def test_ingest_upserts_existing_row(self):
        ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[make_record(timestamp=utc(2025, 1, 1, 12))],
        )

        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[make_record(timestamp=utc(2025, 1, 1, 12), close=Decimal("107"))],
        )

        self.assertEqual(result.inserted, 0)
        self.assertEqual(result.updated, 1)
        self.assertEqual(Candle.objects.count(), 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("107"))

    def test_repeated_delivery_does_not_create_duplicates(self):
        records = [make_record(timestamp=utc(2025, 1, 1, 12))]
        ingest_candles(instrument=self.instrument, timeframe="1h", records=records)
        ingest_candles(instrument=self.instrument, timeframe="1h", records=records)

        self.assertEqual(Candle.objects.count(), 1)

    def test_same_timestamp_in_batch_keeps_last_row(self):
        records = [
            make_record(timestamp=utc(2025, 1, 1, 12), close=Decimal("105")),
            make_record(timestamp=utc(2025, 1, 1, 12), close=Decimal("106")),
        ]

        result = ingest_candles(instrument=self.instrument, timeframe="1h", records=records)

        self.assertEqual(result.accepted, 1)
        self.assertEqual(Candle.objects.count(), 1)
        self.assertEqual(Candle.objects.get().close, Decimal("106"))

    def test_invalid_rows_are_reported_and_not_written(self):
        records = [
            make_record(timestamp=utc(2025, 1, 1, 12)),
            make_record(timestamp=utc(2025, 1, 1, 13), high=Decimal("101")),
            make_record(timestamp=utc(2025, 1, 1, 14, 30)),
        ]

        result = ingest_candles(instrument=self.instrument, timeframe="1h", records=records)

        self.assertEqual(result.inserted, 1)
        self.assertEqual([row.index for row in result.rejected], [1, 2])
        self.assertIn("high", result.rejected[0].reason)
        self.assertIn("aligned", result.rejected[1].reason)
        self.assertEqual(Candle.objects.count(), 1)

    def test_all_invalid_rows_write_nothing(self):
        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[make_record(volume=Decimal("-5"))],
        )

        self.assertEqual(result.accepted, 0)
        self.assertEqual(len(result.rejected), 1)
        self.assertEqual(Candle.objects.count(), 0)

    def test_empty_input_is_a_no_op(self):
        result = ingest_candles(instrument=self.instrument, timeframe="1h", records=[])

        self.assertEqual(result.inserted, 0)
        self.assertEqual(result.updated, 0)
        self.assertEqual(result.rejected, [])

    def test_unknown_timeframe_raises(self):
        with self.assertRaises(ValueError):
            ingest_candles(instrument=self.instrument, timeframe="2h", records=[])

    def test_ingest_is_scoped_to_instrument_and_timeframe(self):
        other = make_instrument(symbol="ETHUSDT", base_currency="ETH")
        ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[make_record(timestamp=utc(2025, 1, 1, 12))],
        )

        result = ingest_candles(
            instrument=other,
            timeframe="1h",
            records=[make_record(timestamp=utc(2025, 1, 1, 12))],
        )

        self.assertEqual(result.inserted, 1)
        self.assertEqual(Candle.objects.filter(instrument=other).count(), 1)

    def test_large_batch_upserts_in_one_go(self):
        # 48 hourly bars over two days.
        records = [
            make_record(timestamp=utc(2025, 1, 1 + day, hour=hour))
            for day in range(2)
            for hour in range(24)
        ]

        result = ingest_candles(instrument=self.instrument, timeframe="1h", records=records)

        self.assertEqual(result.inserted, 48)
        self.assertEqual(Candle.objects.count(), 48)


CSV_TEXT = """timestamp,open,high,low,close,volume
2025-01-01T12:00:00Z,100,110,95,105,12.5
2025-01-01T13:00:00Z,105,112,104,111,8
2025-01-01T14:00:00Z,111,113,100,101,0
"""


class CandleCSVAdapterTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()
        self.start = utc(2025, 1, 1, 0)
        self.end = utc(2025, 1, 2, 0)

    def fetch(self, csv_text, start=None, end=None):
        adapter = CandleCSVAdapter(csv_text)
        return adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1h",
            start=start or self.start,
            end=end or self.end,
        )

    def test_parses_rows_into_records(self):
        records = self.fetch(CSV_TEXT)

        self.assertEqual(len(records), 3)
        self.assertEqual(records[0].timestamp, utc(2025, 1, 1, 12))
        self.assertEqual(records[0].close, Decimal("105"))
        self.assertIsInstance(records[0].volume, Decimal)

    def test_volume_column_is_optional(self):
        csv_text = "timestamp,open,high,low,close\n2025-01-01T12:00:00Z,100,110,95,105\n"

        records = self.fetch(csv_text)

        self.assertEqual(records[0].volume, Decimal("0"))

    def test_rows_outside_window_are_dropped(self):
        records = self.fetch(CSV_TEXT, start=utc(2025, 1, 1, 13), end=utc(2025, 1, 1, 13))

        self.assertEqual([record.timestamp for record in records], [utc(2025, 1, 1, 13)])

    def test_missing_columns_raise(self):
        with self.assertRaises(ValueError):
            self.fetch("timestamp,close\n2025-01-01T12:00:00Z,105\n")

    def test_bad_number_raises_with_line_number(self):
        csv_text = "timestamp,open,high,low,close\n2025-01-01T12:00:00Z,abc,110,95,105\n"

        with self.assertRaises(ValueError) as ctx:
            self.fetch(csv_text)
        self.assertIn("line 2", str(ctx.exception))

    def test_ingest_from_adapter_writes_valid_rows(self):
        class StaticAdapter:
            def fetch_candles(self, *, instrument, timeframe, start, end):
                return [
                    make_record(timestamp=utc(2025, 1, 1, 12)),
                    make_record(timestamp=utc(2025, 1, 1, 13), close=Decimal("108")),
                ]

        result = ingest_from_adapter(
            adapter=StaticAdapter(),
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
        )

        self.assertEqual(result.inserted, 2)
        self.assertEqual(Candle.objects.count(), 2)


class CandleProvenanceTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()
        self.timestamp = utc(2025, 1, 1, 12)

    def ingest(self, **overrides):
        source = overrides.pop("source", "binance")
        record = make_record(timestamp=self.timestamp, **overrides)
        return ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[record],
            source=source,
        )

    def test_new_candle_records_source_and_revision_one(self):
        result = self.ingest(source=" binance ")

        candle = Candle.objects.get()
        self.assertEqual(result.inserted, 1)
        self.assertEqual(result.revised, 0)
        self.assertEqual(candle.source, "binance")
        self.assertEqual(candle.revision, 1)
        self.assertEqual(candle.revisions.count(), 0)

    def test_changed_values_keep_the_previous_version_in_history(self):
        self.ingest(close=Decimal("105"), source="binance")

        result = self.ingest(close=Decimal("107"), source="kraken")

        candle = Candle.objects.get()
        self.assertEqual(result.inserted, 0)
        self.assertEqual(result.updated, 1)
        self.assertEqual(result.revised, 1)
        self.assertEqual(candle.close, Decimal("107"))
        self.assertEqual(candle.source, "kraken")
        self.assertEqual(candle.revision, 2)

        revision = candle.revisions.get()
        self.assertEqual(revision.revision, 1)
        self.assertEqual(revision.source, "binance")
        self.assertEqual(revision.close, Decimal("105"))
        self.assertEqual(revision.replaced_by_source, "kraken")

    def test_identical_redelivery_does_not_bump_revision_or_add_history(self):
        self.ingest(source="binance")

        result = self.ingest(source="kraken")

        candle = Candle.objects.get()
        self.assertEqual(result.updated, 1)
        self.assertEqual(result.revised, 0)
        self.assertEqual(candle.revision, 1)
        # The original source stays: the values did not come from Kraken.
        self.assertEqual(candle.source, "binance")
        self.assertEqual(candle.revisions.count(), 0)

    def test_blank_source_keeps_previous_source_and_backfills_legacy_rows(self):
        self.ingest(source="")
        result = self.ingest(close=Decimal("106"), source="")

        candle = Candle.objects.get()
        self.assertEqual(result.revised, 1)
        self.assertEqual(candle.revision, 2)
        self.assertEqual(candle.source, "")
        revision = candle.revisions.get()
        self.assertEqual(revision.source, "")
        self.assertEqual(revision.replaced_by_source, "")

        # Filling a blank legacy source is provenance metadata, not a data revision.
        result = self.ingest(close=Decimal("106"), source="binance")

        candle.refresh_from_db()
        self.assertEqual(result.revised, 0)
        self.assertEqual(candle.source, "binance")
        self.assertEqual(candle.revision, 2)
        self.assertEqual(candle.revisions.count(), 1)

    def test_ingest_from_adapter_uses_provider_name_and_allows_override(self):
        class NamedAdapter:
            provider_name = "kraken"

            def fetch_candles(self, *, instrument, timeframe, start, end):
                return [make_record(timestamp=utc(2025, 1, 1, 12))]

        result = ingest_from_adapter(
            adapter=NamedAdapter(),
            instrument=self.instrument,
            timeframe="1h",
            start=utc(2025, 1, 1, 0),
            end=utc(2025, 1, 2, 0),
        )
        self.assertEqual(result.inserted, 1)
        self.assertEqual(Candle.objects.get().source, "kraken")

        result = ingest_from_adapter(
            adapter=CandleCSVAdapter(CSV_TEXT),
            instrument=self.instrument,
            timeframe="1h",
            start=utc(2025, 1, 1, 0),
            end=utc(2025, 1, 2, 0),
            source="manual-backfill",
        )
        self.assertEqual(result.inserted, 2)
        self.assertEqual(result.updated, 1)
        self.assertEqual(
            Candle.objects.get(timestamp=utc(2025, 1, 1, 13)).source,
            "manual-backfill",
        )
        # The matching bar from Kraken keeps its original source.
        self.assertEqual(
            Candle.objects.get(timestamp=utc(2025, 1, 1, 12)).source,
            "kraken",
        )

