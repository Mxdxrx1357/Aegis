"""Schema tests for the market data models."""

import uuid
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.markets.models import Candle, CandleRevision, CorporateAction, Instrument


def make_instrument(**overrides):
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
        "tick_size": Decimal("0.01"),
        "lot_size": Decimal("0.001"),
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


def make_candle(instrument, **overrides):
    data = {
        "instrument": instrument,
        "timeframe": Candle.Timeframe.H1,
        "timestamp": datetime(2025, 1, 1, 12, 0, tzinfo=dt_timezone.utc),
        "open": Decimal("100.00"),
        "high": Decimal("110.00"),
        "low": Decimal("95.00"),
        "close": Decimal("105.00"),
        "volume": Decimal("12.5"),
    }
    data.update(overrides)
    return Candle.objects.create(**data)


class InstrumentModelTests(TestCase):
    def test_defaults_and_uuid_primary_key(self):
        instrument = make_instrument()

        self.assertIsInstance(instrument.id, uuid.UUID)
        self.assertEqual(instrument.contract_size, Decimal("1"))
        self.assertEqual(instrument.timezone, "UTC")
        self.assertTrue(instrument.is_active)
        self.assertEqual(str(instrument), "BINANCE:BTCUSDT")

    def test_identity_is_market_exchange_symbol(self):
        first = make_instrument()

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_instrument()

        # Same ticker on another exchange is a different instrument.
        other = make_instrument(exchange="COINBASE")
        self.assertNotEqual(first.pk, other.pk)

        # Same ticker in another market is also different.
        equity = make_instrument(
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            symbol="AAPL",
            base_currency="",
            quote_currency="USD",
        )
        self.assertNotEqual(first.pk, equity.pk)

    def test_positive_tick_size_enforced_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_instrument(tick_size=Decimal("0"))

    def test_clean_normalises_codes(self):
        instrument = Instrument(
            symbol=" ethusdt ",
            name="Ethereum / Tether",
            market=Instrument.Market.CRYPTO,
            exchange=" binance ",
            base_currency="eth",
            quote_currency="usdt",
        )
        instrument.clean()

        self.assertEqual(instrument.symbol, "ETHUSDT")
        self.assertEqual(instrument.exchange, "BINANCE")
        self.assertEqual(instrument.base_currency, "ETH")
        self.assertEqual(instrument.quote_currency, "USDT")

    def test_decimal_fields_round_trip_without_binary_error(self):
        instrument = Instrument.objects.get(pk=make_instrument().pk)

        self.assertIsInstance(instrument.tick_size, Decimal)
        self.assertEqual(instrument.tick_size, Decimal("0.01"))
        self.assertEqual(instrument.lot_size, Decimal("0.001"))


class CandleModelTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def test_create_valid_candle(self):
        candle = make_candle(self.instrument)

        self.assertEqual(candle.timeframe, "1h")
        self.assertEqual(candle.open, Decimal("100.00"))
        self.assertEqual(candle.volume, Decimal("12.5"))
        self.assertEqual(candle.source, "")
        self.assertEqual(candle.revision, 1)

    def test_candle_revision_must_be_positive(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(self.instrument, revision=0)

    def test_candle_revisions_are_unique_per_candle_and_cascade_on_delete(self):
        candle = make_candle(self.instrument)
        revision = CandleRevision.objects.create(
            candle=candle,
            revision=1,
            source="binance",
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("95"),
            close=Decimal("105"),
            volume=Decimal("12.5"),
            replaced_by_source="kraken",
        )
        self.assertEqual(candle.revisions.get(), revision)

        with self.assertRaises(IntegrityError), transaction.atomic():
            CandleRevision.objects.create(
                candle=candle,
                revision=1,
                open=Decimal("100"),
                high=Decimal("110"),
                low=Decimal("95"),
                close=Decimal("105"),
                volume=Decimal("12.5"),
            )

        with self.assertRaises(IntegrityError), transaction.atomic():
            CandleRevision.objects.create(
                candle=candle,
                revision=0,
                open=Decimal("100"),
                high=Decimal("110"),
                low=Decimal("95"),
                close=Decimal("105"),
                volume=Decimal("12.5"),
            )

        candle.delete()
        self.assertEqual(CandleRevision.objects.count(), 0)

    def test_decimal_precision_is_preserved(self):
        candle = make_candle(
            self.instrument,
            open=Decimal("0.00000001"),
            high=Decimal("0.00000002"),
            low=Decimal("0.00000001"),
            close=Decimal("0.00000002"),
        )
        candle.refresh_from_db()

        self.assertEqual(candle.open, Decimal("0.00000001"))
        self.assertEqual(candle.close, Decimal("0.00000002"))

    def test_unique_instrument_timeframe_timestamp(self):
        make_candle(self.instrument)

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(self.instrument)

        # Same timestamp with another timeframe is allowed.
        make_candle(self.instrument, timeframe=Candle.Timeframe.D1)

        # Same timeframe and timestamp with another instrument is allowed.
        other = make_instrument(symbol="ETHUSDT", base_currency="ETH")
        make_candle(other)

    def test_high_must_cover_open_and_close(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(self.instrument, high=Decimal("101.00"), close=Decimal("105.00"))

    def test_low_must_not_exceed_open_and_close(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(self.instrument, low=Decimal("101.00"))

    def test_prices_must_be_positive(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(
                self.instrument,
                open=Decimal("-1"),
                high=Decimal("1"),
                low=Decimal("-2"),
                close=Decimal("1"),
            )

    def test_volume_cannot_be_negative(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_candle(self.instrument, volume=Decimal("-1"))

    def test_clean_reports_inconsistent_ohlc(self):
        candle = Candle(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            timestamp=timezone.now(),
            open=Decimal("100"),
            high=Decimal("90"),
            low=Decimal("95"),
            close=Decimal("105"),
            volume=Decimal("1"),
        )
        with self.assertRaises(ValidationError) as ctx:
            candle.full_clean()
        self.assertIn("high", ctx.exception.message_dict)

    def test_clean_rejects_naive_timestamp(self):
        candle = Candle(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            timestamp=datetime(2025, 1, 1, 12, 0),
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("95"),
            close=Decimal("105"),
        )
        with self.assertRaises(ValidationError) as ctx:
            candle.full_clean()
        self.assertIn("timestamp", ctx.exception.message_dict)

    def test_clean_accepts_valid_candle_and_volume_zero(self):
        candle = Candle(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            timestamp=timezone.now(),
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("95"),
            close=Decimal("105"),
            volume=Decimal("0"),
        )
        candle.full_clean()  # Must not raise.

    def test_candles_ordered_by_timestamp(self):
        later = make_candle(self.instrument, timestamp=datetime(2025, 1, 1, 13, tzinfo=dt_timezone.utc))
        earlier = make_candle(self.instrument, timestamp=datetime(2025, 1, 1, 12, tzinfo=dt_timezone.utc))

        self.assertEqual(list(Candle.objects.all()), [earlier, later])

    def test_deleting_instrument_with_candles_is_protected(self):
        make_candle(self.instrument)

        with self.assertRaises(ProtectedError):
            self.instrument.delete()
        self.assertTrue(Instrument.objects.filter(pk=self.instrument.pk).exists())


class CorporateActionModelTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument(
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            symbol="AAPL",
            base_currency="",
            quote_currency="USD",
        )

    def test_create_dividend(self):
        action = CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=datetime(2025, 3, 1, tzinfo=dt_timezone.utc).date(),
            amount=Decimal("0.25"),
            currency="USD",
        )
        self.assertEqual(action.status, CorporateAction.Status.PENDING)
        self.assertEqual(str(action), "NASDAQ:AAPL dividend ex 2025-03-01")

    def test_create_split(self):
        action = CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.SPLIT,
            ex_date=datetime(2025, 4, 1, tzinfo=dt_timezone.utc).date(),
            ratio=Decimal("2"),
        )
        self.assertEqual(action.ratio, Decimal("2"))

    def test_unique_event_per_instrument(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=datetime(2025, 3, 1, tzinfo=dt_timezone.utc).date(),
            amount=Decimal("0.25"),
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            CorporateAction.objects.create(
                instrument=self.instrument,
                action_type=CorporateAction.ActionType.DIVIDEND,
                ex_date=datetime(2025, 3, 1, tzinfo=dt_timezone.utc).date(),
                amount=Decimal("0.30"),
            )

    def test_dividend_requires_amount(self):
        action = CorporateAction(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=datetime(2025, 3, 1, tzinfo=dt_timezone.utc).date(),
        )
        with self.assertRaises(ValidationError) as ctx:
            action.full_clean()
        self.assertIn("amount", ctx.exception.message_dict)

    def test_split_requires_ratio(self):
        action = CorporateAction(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.SPLIT,
            ex_date=datetime(2025, 4, 1, tzinfo=dt_timezone.utc).date(),
        )
        with self.assertRaises(ValidationError) as ctx:
            action.full_clean()
        self.assertIn("ratio", ctx.exception.message_dict)

    def test_deleting_instrument_with_actions_is_protected(self):
        CorporateAction.objects.create(
            instrument=self.instrument,
            action_type=CorporateAction.ActionType.DIVIDEND,
            ex_date=datetime(2025, 3, 1, tzinfo=dt_timezone.utc).date(),
            amount=Decimal("0.25"),
        )
        with self.assertRaises(ProtectedError):
            self.instrument.delete()
