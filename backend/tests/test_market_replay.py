"""Tests for deterministic historical market-data replay."""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.markets.models import Candle, Instrument
from apps.markets.replay import (
    ReplayError,
    canonical_decimal,
    canonical_json,
    canonical_timestamp,
    replay_candles,
)


def utc(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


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


def make_candle(instrument, timestamp, close="105", **overrides):
    close_value = Decimal(close)
    data = {
        "instrument": instrument,
        "timeframe": Candle.Timeframe.H1,
        "timestamp": timestamp,
        "open": Decimal("100.00"),
        "high": Decimal("110.00"),
        "low": Decimal("95.00"),
        "close": close_value,
        "volume": Decimal("12.500"),
        "source": "binance",
        "revision": 1,
    }
    data.update(overrides)
    return Candle.objects.create(**data)


class CanonicalFormattingTests(TestCase):
    def test_decimal_formatting_strips_scale_and_avoids_exponents(self):
        self.assertEqual(canonical_decimal(Decimal("100.00")), "100")
        self.assertEqual(canonical_decimal(Decimal("0.5000")), "0.5")
        self.assertEqual(canonical_decimal(Decimal("0.00000001")), "0.00000001")
        self.assertEqual(canonical_decimal(Decimal("1E+2")), "100")
        self.assertEqual(canonical_decimal(Decimal("-0.00")), "0")
        self.assertEqual(canonical_decimal(Decimal("0")), "0")

    def test_timestamp_is_utc_with_z_and_rejects_naive(self):
        aware = datetime(
            2025,
            1,
            1,
            12,
            tzinfo=dt_timezone(timedelta(hours=3)),
        )
        self.assertEqual(canonical_timestamp(aware), "2025-01-01T09:00:00Z")
        with self.assertRaises(ReplayError):
            canonical_timestamp(datetime(2025, 1, 1, 12))


class ReplayTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def test_bars_are_ordered_and_canonical(self):
        make_candle(self.instrument, utc(2025, 1, 1, 1), close="101.50")
        make_candle(self.instrument, utc(2025, 1, 1, 0), close="100")

        result = replay_candles(self.instrument, "1h")

        self.assertEqual(result.bar_count, 2)
        self.assertEqual(
            [bar["timestamp"] for bar in result.bars],
            ["2025-01-01T00:00:00Z", "2025-01-01T01:00:00Z"],
        )
        first = result.bars[0]
        self.assertEqual(first["open"], "100")
        self.assertEqual(first["high"], "110")
        self.assertEqual(first["low"], "95")
        self.assertEqual(first["close"], "100")
        self.assertEqual(first["volume"], "12.5")
        self.assertEqual(first["source"], "binance")
        self.assertEqual(first["revision"], 1)
        self.assertEqual(result.bars[1]["close"], "101.5")

    def test_digest_is_the_sha256_of_the_canonical_lines(self):
        make_candle(self.instrument, utc(2025, 1, 1, 0))
        make_candle(self.instrument, utc(2025, 1, 1, 1), close="106")

        result = replay_candles(self.instrument, "1h")
        text = "\n".join(canonical_json(bar) for bar in result.bars)

        self.assertEqual(result.digest, hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual(result.summary()["digest"], result.digest)
        self.assertEqual(result.summary()["digest_algorithm"], "sha256")

    def test_digest_does_not_depend_on_insertion_order_or_instrument(self):
        other = make_instrument(symbol="ETHUSDT", base_currency="ETH")
        timestamps = [utc(2025, 1, 1, 0), utc(2025, 1, 1, 1), utc(2025, 1, 1, 2)]
        for hour, timestamp in enumerate(timestamps):
            make_candle(self.instrument, timestamp, close=str(100 + hour))
        for hour, timestamp in reversed(list(enumerate(timestamps))):
            make_candle(other, timestamp, close=str(100 + hour))

        first = replay_candles(self.instrument, "1h")
        second = replay_candles(other, "1h")

        self.assertEqual(first.digest, second.digest)
        self.assertEqual(first.bars, second.bars)

    def test_digest_changes_when_stored_values_change(self):
        candle = make_candle(self.instrument, utc(2025, 1, 1, 0))
        before = replay_candles(self.instrument, "1h").digest

        candle.close = Decimal("106")
        candle.revision = 2
        candle.save(update_fields=["close", "revision", "updated_at"])

        after = replay_candles(self.instrument, "1h")
        self.assertNotEqual(before, after.digest)
        self.assertEqual(after.bars[0]["revision"], 2)
        self.assertEqual(after.revised_bar_count, 1)

    def test_filters_are_inclusive_and_source_matches_exactly(self):
        make_candle(self.instrument, utc(2025, 1, 1, 0), source="binance")
        make_candle(self.instrument, utc(2025, 1, 1, 1), source="kraken")
        make_candle(self.instrument, utc(2025, 1, 1, 2), source="binance")
        make_candle(self.instrument, utc(2025, 1, 1, 3), source="binance")

        ranged = replay_candles(
            self.instrument,
            "1h",
            start=utc(2025, 1, 1, 1),
            end=utc(2025, 1, 1, 2),
        )
        self.assertEqual(
            [bar["timestamp"] for bar in ranged.bars],
            ["2025-01-01T01:00:00Z", "2025-01-01T02:00:00Z"],
        )

        sourced = replay_candles(self.instrument, "1h", source="binance")
        self.assertEqual(
            [bar["timestamp"] for bar in sourced.bars],
            [
                "2025-01-01T00:00:00Z",
                "2025-01-01T02:00:00Z",
                "2025-01-01T03:00:00Z",
            ],
        )
        self.assertEqual(sourced.sources, ["binance"])
        self.assertEqual(sourced.summary()["filters"]["source"], "binance")

        missing_source = replay_candles(self.instrument, "1h", source="stooq")
        self.assertEqual(missing_source.bar_count, 0)
        self.assertEqual(missing_source.sources, [])

    def test_summary_lists_sources_and_revised_bars(self):
        make_candle(self.instrument, utc(2025, 1, 1, 0), source="kraken")
        make_candle(self.instrument, utc(2025, 1, 1, 1), source="binance", revision=3)

        summary = replay_candles(self.instrument, "1h").summary()

        self.assertEqual(summary["sources"], ["binance", "kraken"])
        self.assertEqual(summary["revised_bar_count"], 1)
        self.assertEqual(summary["bar_count"], 2)
        self.assertEqual(summary["first_timestamp"], "2025-01-01T00:00:00Z")
        self.assertEqual(summary["last_timestamp"], "2025-01-01T01:00:00Z")
        self.assertEqual(
            summary["instrument"],
            {"id": str(self.instrument.id), "exchange": "BINANCE", "symbol": "BTCUSDT"},
        )

    def test_fixed_timeframe_gap_counts_missing_bars(self):
        make_candle(self.instrument, utc(2025, 1, 1, 0))
        make_candle(self.instrument, utc(2025, 1, 1, 3))
        make_candle(self.instrument, utc(2025, 1, 1, 4))

        result = replay_candles(self.instrument, "1h")

        self.assertEqual(result.missing_bars, 2)
        self.assertEqual(result.gap_count, 1)
        self.assertEqual(
            result.gaps,
            [
                {
                    "after": "2025-01-01T00:00:00Z",
                    "before": "2025-01-01T03:00:00Z",
                    "missing": 2,
                }
            ],
        )
        self.assertEqual(result.summary()["missing_bars"], 2)
        self.assertFalse(result.summary()["gap_list_truncated"])

    def test_contiguous_bars_report_no_gaps(self):
        for hour in range(4):
            make_candle(self.instrument, utc(2025, 1, 1, hour))

        result = replay_candles(self.instrument, "1h")

        self.assertEqual(result.missing_bars, 0)
        self.assertEqual(result.gap_count, 0)
        self.assertEqual(result.gaps, [])

    def test_weekly_gaps_are_counted_in_weeks(self):
        make_candle(self.instrument, utc(2025, 1, 6), timeframe="1w")  # Monday
        make_candle(self.instrument, utc(2025, 1, 27), timeframe="1w")
        make_candle(self.instrument, utc(2025, 2, 3), timeframe="1w")

        result = replay_candles(self.instrument, "1w")

        self.assertEqual(result.missing_bars, 2)
        self.assertEqual(result.gap_count, 1)
        self.assertEqual(result.gaps[0]["missing"], 2)

    def test_monthly_gaps_handle_year_rollover(self):
        for timestamp in (
            utc(2024, 12, 1),
            utc(2025, 1, 1),
            utc(2025, 3, 1),
            utc(2025, 4, 1),
        ):
            make_candle(self.instrument, timestamp, timeframe="1mo")

        result = replay_candles(self.instrument, "1mo")

        self.assertEqual(result.missing_bars, 1)
        self.assertEqual(result.gap_count, 1)
        self.assertEqual(
            result.gaps,
            [
                {
                    "after": "2025-01-01T00:00:00Z",
                    "before": "2025-03-01T00:00:00Z",
                    "missing": 1,
                }
            ],
        )

    def test_empty_replay_has_empty_input_digest(self):
        result = replay_candles(self.instrument, "1h")

        self.assertEqual(result.bar_count, 0)
        self.assertEqual(result.bars, [])
        self.assertEqual(result.missing_bars, 0)
        self.assertEqual(result.digest, hashlib.sha256(b"").hexdigest())
        summary = result.summary()
        self.assertIsNone(summary["first_timestamp"])
        self.assertIsNone(summary["last_timestamp"])
        self.assertEqual(summary["sources"], [])

    def test_invalid_arguments_raise_replay_error(self):
        make_candle(self.instrument, utc(2025, 1, 1, 0))

        with self.assertRaises(ReplayError):
            replay_candles(self.instrument, "2h")
        with self.assertRaises(ReplayError):
            replay_candles(self.instrument, "1h", start=datetime(2025, 1, 1))
        with self.assertRaises(ReplayError):
            replay_candles(self.instrument, "1h", end=datetime(2025, 1, 2))
        with self.assertRaises(ReplayError):
            replay_candles(
                self.instrument,
                "1h",
                start=utc(2025, 1, 2),
                end=utc(2025, 1, 1),
            )


class ReplayCommandTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()
        make_candle(self.instrument, utc(2025, 1, 1, 0), close="100")
        make_candle(self.instrument, utc(2025, 1, 1, 2), close="102")

    def run_command(self, *args):
        out = StringIO()
        call_command("replay_market_data", *args, stdout=out)
        return out.getvalue()

    def test_summary_by_exchange_symbol_is_case_insensitive(self):
        output = self.run_command(
            "--instrument", "binance:btcusdt", "--timeframe", "1h"
        )
        summary = json.loads(output)

        self.assertEqual(summary["bar_count"], 2)
        self.assertEqual(summary["missing_bars"], 1)
        self.assertEqual(summary["gap_count"], 1)
        self.assertEqual(summary["instrument"]["symbol"], "BTCUSDT")
        self.assertEqual(len(summary["digest"]), 64)

    def test_uuid_and_datetime_filters_are_accepted(self):
        output = self.run_command(
            "--instrument", str(self.instrument.id),
            "--timeframe", "1h",
            "--start", "2025-01-01T01:00:00Z",
            "--end", "2025-01-01T02:00Z",
        )
        summary = json.loads(output)

        self.assertEqual(summary["bar_count"], 1)
        self.assertEqual(summary["first_timestamp"], "2025-01-01T02:00:00Z")
        self.assertEqual(summary["missing_bars"], 0)
        self.assertEqual(summary["filters"]["start"], "2025-01-01T01:00:00Z")

    def test_jsonl_lines_match_canonical_bars_and_summary_digest(self):
        lines = self.run_command(
            "--instrument", "BINANCE:BTCUSDT", "--timeframe", "1h", "--format", "jsonl"
        ).splitlines()

        self.assertEqual(len(lines), 2)
        expected = replay_candles(self.instrument, "1h")
        self.assertEqual([json.loads(line) for line in lines], expected.bars)
        self.assertEqual(lines, [canonical_json(bar) for bar in expected.bars])
        text = "\n".join(lines)
        self.assertEqual(
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
            expected.digest,
        )

    def test_fail_on_gaps_raises_after_printing(self):
        out = StringIO()
        with self.assertRaisesMessage(CommandError, "1 missing bar(s) across 1 gap(s)"):
            call_command(
                "replay_market_data",
                "--instrument", str(self.instrument.id),
                "--timeframe", "1h",
                "--fail-on-gaps",
                stdout=out,
            )
        self.assertEqual(json.loads(out.getvalue())["missing_bars"], 1)

    def test_fail_on_gaps_succeeds_without_gaps(self):
        output = self.run_command(
            "--instrument", str(self.instrument.id),
            "--timeframe", "1h",
            "--start", "2025-01-01T00:00:00Z",
            "--end", "2025-01-01T00:00:00Z",
            "--fail-on-gaps",
            "--format", "jsonl",
        )
        self.assertEqual(len(output.splitlines()), 1)

    def test_unknown_instrument_and_bad_start_raise_command_error(self):
        with self.assertRaisesMessage(CommandError, "Unknown instrument"):
            self.run_command("--instrument", "BTCUSDT", "--timeframe", "1h")
        with self.assertRaisesMessage(CommandError, "No instrument matches"):
            self.run_command("--instrument", "KRAKEN:BTCUSDT", "--timeframe", "1h")
        with self.assertRaisesMessage(CommandError, "No instrument with id"):
            self.run_command("--instrument", str(uuid.uuid4()), "--timeframe", "1h")
        with self.assertRaisesMessage(CommandError, "Invalid --start"):
            self.run_command(
                "--instrument", str(self.instrument.id),
                "--timeframe", "1h",
                "--start", "not-a-date",
            )
