"""Tests for corporate action adjustment and ingestion handling."""

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase

from apps.markets.corporate_actions import (
    apply_corporate_actions,
)
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.models import Candle, CorporateAction, Instrument


def utc(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


def make_record(timestamp=None, **overrides):
    data = {
        "timestamp": timestamp or utc(2025, 1, 1, 12),
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("10"),
    }
    data.update(overrides)
    return CandleRecord(**data)


def make_instrument(**overrides):
    data = {
        "symbol": "AAPL",
        "name": "Apple",
        "market": Instrument.Market.EQUITY,
        "exchange": "NASDAQ",
        "base_currency": "",
        "quote_currency": "USD",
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
        "volume": Decimal("10"),
    }
    data.update(overrides)
    return CandleRecord(**data)


class CorporateActionAdjustmentTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def _action(self, **overrides):
        data = {
            "instrument": self.instrument,
            "action_type": CorporateAction.ActionType.DIVIDEND,
            "ex_date": utc(2025, 1, 2).date(),
            "amount": Decimal("5"),
            "status": CorporateAction.Status.APPLIED,
        }
        data.update(overrides)
        return CorporateAction.objects.create(**data)

    def test_dividend_subtracts_amount_before_ex_date(self):
        action = self._action()
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.open, Decimal("95"))
        self.assertEqual(result.high, Decimal("105"))
        self.assertEqual(result.low, Decimal("90"))
        self.assertEqual(result.close, Decimal("100"))
        self.assertEqual(result.volume, Decimal("10"))

    def test_bars_on_or_after_ex_date_are_unchanged(self):
        action = self._action()
        record = make_record(timestamp=utc(2025, 1, 2, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("105"))

    def test_split_divides_prices_and_multiplies_volume(self):
        action = self._action(
            action_type=CorporateAction.ActionType.SPLIT,
            amount=None,
            ratio=Decimal("2"),
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.open, Decimal("50"))
        self.assertEqual(result.close, Decimal("52.5"))
        self.assertEqual(result.volume, Decimal("20"))

    def test_reverse_split_multiplies_prices_and_divides_volume(self):
        action = self._action(
            action_type=CorporateAction.ActionType.REVERSE_SPLIT,
            amount=None,
            ratio=Decimal("2"),
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.open, Decimal("200"))
        self.assertEqual(result.close, Decimal("210"))
        self.assertEqual(result.volume, Decimal("5"))

    def test_pending_action_does_not_adjust(self):
        action = self._action(status=CorporateAction.Status.PENDING)
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("105"))

    def test_cancelled_action_does_not_adjust(self):
        action = self._action(status=CorporateAction.Status.CANCELLED)
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("105"))

    def test_multiple_actions_compound_in_ex_date_order(self):
        first = self._action(
            action_type=CorporateAction.ActionType.SPLIT,
            amount=None,
            ratio=Decimal("2"),
            ex_date=utc(2025, 1, 2).date(),
        )
        second = self._action(
            action_type=CorporateAction.ActionType.DIVIDEND,
            amount=Decimal("1"),
            ex_date=utc(2025, 1, 3).date(),
            status=CorporateAction.Status.APPLIED,
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [first, second])[0]

        # Split first: 100/2=50, 105/2=52.5; then dividend: 50-1=49, 52.5-1=51.5
        self.assertEqual(result.open, Decimal("49"))
        self.assertEqual(result.close, Decimal("51.5"))

    def test_future_event_adjusts_past_bars(self):
        action = self._action(ex_date=utc(2025, 12, 31).date())
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("100"))

    def test_bad_adjustment_leaves_row_unchanged(self):
        # Dividend larger than price would make prices negative.
        action = self._action(amount=Decimal("200"))
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("105"))

    def test_zero_split_ratio_is_ignored(self):
        action = self._action(
            action_type=CorporateAction.ActionType.SPLIT,
            amount=None,
            ratio=Decimal("0"),
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = apply_corporate_actions([record], [action])[0]

        self.assertEqual(result.close, Decimal("105"))


class CorporateActionIngestionTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def test_applied_action_adjusts_ingested_candle(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=utc(2025, 1, 2).date(),
            amount=Decimal("5"),
            status=CorporateAction.Status.APPLIED,
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[record],
        )

        self.assertEqual(result.inserted, 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("100"))

    def test_pending_action_does_not_adjust_ingested_candle(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=utc(2025, 1, 2).date(),
            amount=Decimal("5"),
            status=CorporateAction.Status.PENDING,
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[record],
        )

        self.assertEqual(result.inserted, 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("105"))

    def test_raw_mode_skips_adjustment(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=utc(2025, 1, 2).date(),
            amount=Decimal("5"),
            status=CorporateAction.Status.APPLIED,
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = ingest_candles(
            instrument=self.instrument,
            timeframe="1h",
            records=[record],
            apply_adjustments=False,
        )

        self.assertEqual(result.inserted, 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("105"))

    def test_repeated_ingestion_is_idempotent_with_actions(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=utc(2025, 1, 2).date(),
            amount=Decimal("5"),
            status=CorporateAction.Status.APPLIED,
        )
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        ingest_candles(instrument=self.instrument, timeframe="1h", records=[record])
        ingest_candles(instrument=self.instrument, timeframe="1h", records=[record])

        self.assertEqual(Candle.objects.count(), 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("100"))

    def test_malformed_csv_raises(self):
        from apps.markets.ingestion import CandleCSVAdapter

        adapter = CandleCSVAdapter("timestamp,open,high,low,close\n2025-01-01T12:00:00Z,abc,110,95,105\n")
        with self.assertRaises(ValueError):
            adapter.fetch_candles(
                instrument=self.instrument,
                timeframe="1h",
                start=utc(2025, 1, 1, 0),
                end=utc(2025, 1, 2, 0),
            )

    def test_unknown_exchange_instrument_still_ingests(self):
        instrument = make_instrument(exchange="UNKNOWNEX")
        record = make_record(timestamp=utc(2025, 1, 1, 12))

        result = ingest_candles(instrument=instrument, timeframe="1h", records=[record])

        self.assertEqual(result.inserted, 1)
        self.assertEqual(Candle.objects.filter(instrument=instrument).count(), 1)
