"""Shared contract conformance tests for every market data adapter.

Every shipped adapter (Binance, Kraken, Stooq, Yahoo Finance and the CSV
reader) is checked
against the same contract declared by
``apps.markets.ingestion.MarketDataAdapter``. Fake in-memory transports
answer with small, hand-built payloads, so no test touches the network or
needs provider sample files. A new adapter joins the suite by subclassing
``MarketDataAdapterContractTests`` (or ``TransportAdapterContractTests`` for
an HTTP transport) and configuring the fixtures in ``setUp``.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase

from apps.markets.adapters import (
    BinanceSpotAdapter,
    KrakenSpotAdapter,
    MarketDataProviderError,
    ProviderNotSupportedError,
    StooqDailyAdapter,
    YahooFinanceAdapter,
)
from apps.markets.adapters import (
    MarketDataAdapter as ExportedAdapter,
    ProviderNotSupportedError as ExportedError,
)
from apps.markets.ingestion import (
    CandleCSVAdapter,
    CandleRecord,
    MarketDataAdapter,
    ProviderNotSupportedError as IngestionError,
    adapter_source,
    ingest_from_adapter,
    is_aligned,
    validate_record,
)
from apps.markets.models import Candle, Instrument

CRYPTO = {
    "symbol": "BTCUSDT",
    "name": "Bitcoin / Tether",
    "market": Instrument.Market.CRYPTO,
    "exchange": "KRAKEN",
    "base_currency": "BTC",
    "quote_currency": "USDT",
}
EQUITY = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "market": Instrument.Market.EQUITY,
    "exchange": "NASDAQ",
    "base_currency": "AAPL",
    "quote_currency": "USD",
}


def utc(year, month, day, hour=0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=dt_timezone.utc)


def make_instrument(**overrides) -> Instrument:
    data = dict(CRYPTO)
    data.update(overrides)
    return Instrument.objects.create(**data)


class MarketDataAdapterContract:
    """Shared checks; subclasses build ``self.adapter`` and the fixtures.

    Mix in with ``TestCase`` after the fixtures: ``class MyTests(TransportAdapterContract, TestCase)``.
    """

    provider_name = ""
    timeframe = ""
    start: datetime = None
    end: datetime = None
    expected_timestamps: list[datetime] = []

    def fetch(self, *, adapter=None, instrument=None, timeframe=None, start=None, end=None):
        return (adapter or self.adapter).fetch_candles(
            instrument=instrument or self.instrument,
            timeframe=self.timeframe if timeframe is None else timeframe,
            start=self.start if start is None else start,
            end=self.end if end is None else end,
        )

    # -- protocol and provenance -------------------------------------------

    def test_adapter_satisfies_the_shared_protocol(self):
        # Both import paths name the same protocol class.
        self.assertIs(ExportedAdapter, MarketDataAdapter)
        self.assertIs(ExportedError, IngestionError)
        self.assertTrue(issubclass(ProviderNotSupportedError, ValueError))
        self.assertIsInstance(self.adapter, MarketDataAdapter)
        self.assertIsInstance(self.provider_name, str)
        self.assertTrue(self.provider_name.strip())
        self.assertEqual(self.adapter.provider_name, self.provider_name)
        self.assertEqual(adapter_source(self.adapter), self.provider_name)

    # -- records -----------------------------------------------------------

    def test_fetch_returns_ascending_valid_records_inside_the_window(self):
        records = self.fetch()
        self.assertIsInstance(records, list)
        self.assertEqual(len(records), len(self.expected_timestamps))
        self.assertEqual([r.timestamp for r in records], list(self.expected_timestamps))
        for record in records:
            self.assertIsInstance(record, CandleRecord)
            self.assertIsNotNone(record.timestamp.tzinfo)
            self.assertEqual(record.timestamp.utcoffset(), timedelta(0))
            self.assertTrue(is_aligned(record.timestamp, self.timeframe))
            self.assertGreaterEqual(record.timestamp, self.start)
            self.assertLessEqual(record.timestamp, self.end)
            self.assertIsNone(validate_record(record, self.timeframe))
            self.assertGreater(record.high, 0)
            self.assertGreaterEqual(record.high, max(record.open, record.close))
            self.assertLessEqual(record.low, min(record.open, record.close))
        for record in records[1:]:
            self.assertGreater(record.timestamp, records[0].timestamp)
        timestamps = [record.timestamp for record in records]
        self.assertEqual(timestamps, sorted(set(timestamps)))

    def test_fetch_accepts_window_bounds_with_other_utc_offsets(self):
        plus_two = dt_timezone(timedelta(hours=2))
        records = self.fetch(
            start=self.start.astimezone(plus_two),
            end=self.end.astimezone(plus_two),
        )
        self.assertEqual([r.timestamp for r in records], list(self.expected_timestamps))
        for record in records:
            self.assertEqual(record.timestamp.utcoffset(), timedelta(0))

    def test_records_ingest_with_the_provider_as_source(self):
        records = self.fetch()
        result = ingest_from_adapter(
            adapter=self.adapter,
            instrument=self.instrument,
            timeframe=self.timeframe,
            start=self.start,
            end=self.end,
        )
        self.assertEqual(result.inserted, len(records))
        self.assertEqual(result.updated, 0)
        self.assertEqual(result.rejected, [])
        stored = list(
            Candle.objects.filter(
                instrument=self.instrument, timeframe=self.timeframe
            ).order_by("timestamp")
        )
        self.assertEqual([c.timestamp for c in stored], list(self.expected_timestamps))
        for candle in stored:
            self.assertEqual(candle.source, self.provider_name)
            self.assertEqual(candle.revision, 1)

        # Delivering the same rows again is idempotent.
        again = ingest_from_adapter(
            adapter=self.adapter,
            instrument=self.instrument,
            timeframe=self.timeframe,
            start=self.start,
            end=self.end,
        )
        self.assertEqual(again.inserted, 0)
        self.assertEqual(again.updated, len(records))
        self.assertEqual(again.revised, 0)
        self.assertEqual(again.rejected, [])
        self.assertEqual(Candle.objects.filter(instrument=self.instrument).count(), len(records))

    # -- rejected requests -------------------------------------------------

    def test_unknown_timeframe_raises_value_error(self):
        with self.assertRaises(ValueError):
            self.fetch(timeframe="3m")

    def test_naive_datetimes_and_reversed_window_raise_value_error(self):
        with self.assertRaises(ValueError):
            self.fetch(start=datetime(2025, 1, 6, 0), end=self.end)
        with self.assertRaises(ValueError):
            self.fetch(start=self.start, end=datetime(2025, 1, 6, 0))
        with self.assertRaises(ValueError):
            self.fetch(start=self.end, end=self.start)

    def test_instrument_scope(self):
        self.assert_instrument_scope()

    def assert_instrument_scope(self):
        raise NotImplementedError


class TransportAdapterContract(MarketDataAdapterContract):
    """Extra checks for adapters that read from an HTTP transport."""

    def test_provider_failure_raises_market_data_provider_error(self):
        with self.assertRaises(MarketDataProviderError):
            self.fetch(adapter=self.failing_adapter)

    def test_unusable_provider_payload_raises_market_data_provider_error(self):
        with self.assertRaises(MarketDataProviderError):
            self.fetch(adapter=self.bad_payload_adapter)


class BinanceContractTests(TransportAdapterContract, TestCase):
    provider_name = "binance"
    timeframe = "1h"

    def setUp(self):
        self.instrument = make_instrument(exchange="BINANCE")
        self.start = utc(2025, 1, 6, 0)
        self.end = utc(2025, 1, 6, 2)
        self.expected_timestamps = [utc(2025, 1, 6, 0), utc(2025, 1, 6, 1), utc(2025, 1, 6, 2)]
        # Out-of-window rows on both sides are returned by the provider and
        # must be dropped by the adapter.
        self.rows = self.klines(
            [
                utc(2025, 1, 5, 23),
                utc(2025, 1, 6, 0),
                utc(2025, 1, 6, 1),
                utc(2025, 1, 6, 2),
                utc(2025, 1, 6, 3),
            ]
        )
        self.adapter = BinanceSpotAdapter(transport=lambda url: self.rows)
        self.failing_adapter = BinanceSpotAdapter(
            transport=self.raise_provider_error
        )
        self.bad_payload_adapter = BinanceSpotAdapter(
            transport=lambda url: {"code": -1121, "msg": "Invalid symbol."}
        )

    @staticmethod
    def raise_provider_error(url):
        raise MarketDataProviderError("Binance API returned HTTP 503.")

    @staticmethod
    def klines(timestamps):
        rows = []
        epoch = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)
        for index, timestamp in enumerate(timestamps):
            open_ms = int((timestamp - epoch) / timedelta(milliseconds=1))
            price = 100 + index
            rows.append(
                [
                    open_ms,
                    str(price),
                    str(price + 1),
                    str(price - 1),
                    str(price + Decimal("0.5")),
                    "10.5",
                    open_ms + 3_599_999,
                    "0",
                ]
            )
        return rows

    def assert_instrument_scope(self):
        equity = make_instrument(
            symbol="MSFT", name="Microsoft", exchange="NASDAQ"
        )
        with self.assertRaises(ValueError):
            self.fetch(instrument=equity)


class KrakenContractTests(TransportAdapterContract, TestCase):
    provider_name = "kraken"
    timeframe = "1h"

    def setUp(self):
        self.instrument = make_instrument()
        self.start = utc(2025, 1, 6, 0)
        self.end = utc(2025, 1, 6, 2)
        self.expected_timestamps = [utc(2025, 1, 6, 0), utc(2025, 1, 6, 1), utc(2025, 1, 6, 2)]
        rows = self.ohlc(
            [
                utc(2025, 1, 5, 23),
                utc(2025, 1, 6, 0),
                utc(2025, 1, 6, 1),
                utc(2025, 1, 6, 2),
                utc(2025, 1, 6, 3),
            ]
        )
        payload = {"error": [], "result": {"XXBTZUSD": rows, "last": 1736121600}}
        self.adapter = KrakenSpotAdapter(transport=lambda url: payload)
        self.failing_adapter = KrakenSpotAdapter(transport=self.raise_provider_error)
        self.bad_payload_adapter = KrakenSpotAdapter(
            transport=lambda url: {"error": ["EQuery:Unknown asset pair"], "result": {}}
        )

    @staticmethod
    def raise_provider_error(url):
        raise MarketDataProviderError("Kraken API returned HTTP 503.")

    @staticmethod
    def ohlc(timestamps):
        rows = []
        for index, timestamp in enumerate(timestamps):
            price = Decimal(100 + index)
            rows.append(
                [
                    int(timestamp.timestamp()),
                    str(price),
                    str(price + 1),
                    str(price - 1),
                    str(price + Decimal("0.5")),
                    str(price),
                    "12.25",
                    7,
                ]
            )
        return rows

    def assert_instrument_scope(self):
        equity = make_instrument(symbol="AAPL", name="Apple", market=Instrument.Market.EQUITY, exchange="NASDAQ", base_currency="AAPL", quote_currency="USD")
        with self.assertRaises(ValueError):
            self.fetch(instrument=equity)


class StooqContractTests(TransportAdapterContract, TestCase):
    provider_name = "stooq"
    timeframe = "1d"

    CSV_TEXT = (
        "Date,Open,High,Low,Close,Volume\n"
        "2025-01-01,99,100,98,99.5,1000\n"
        "2025-01-06,103,104,102,103.5,1300\n"
        "2025-01-02,100,102,99,101.5,1100\n"
        "2025-01-07,104,105,103,104.5,1400\n"
        "2025-01-03,101.5,103,101,102.5,1200\n"
    )

    def setUp(self):
        self.instrument = make_instrument(**EQUITY)
        self.start = utc(2025, 1, 2)
        self.end = utc(2025, 1, 6)
        self.expected_timestamps = [utc(2025, 1, 2), utc(2025, 1, 3), utc(2025, 1, 6)]
        self.adapter = StooqDailyAdapter(transport=lambda url: self.CSV_TEXT)
        self.failing_adapter = StooqDailyAdapter(transport=self.raise_provider_error)
        self.bad_payload_adapter = StooqDailyAdapter(transport=lambda url: "")

    @staticmethod
    def raise_provider_error(url):
        raise MarketDataProviderError("Stooq API returned HTTP 503.")

    def assert_instrument_scope(self):
        crypto = make_instrument()
        with self.assertRaises(ValueError):
            self.fetch(instrument=crypto)

    def test_browser_challenge_page_is_reported_as_a_provider_error(self):
        challenge = (
            "<!DOCTYPE html><html><body>This site requires JavaScript "
            "to verify your browser.</body></html>"
        )
        adapter = StooqDailyAdapter(transport=lambda url: challenge)
        with self.assertRaisesMessage(
            MarketDataProviderError, "HTML instead of CSV"
        ):
            adapter.fetch_candles(
                instrument=self.instrument,
                timeframe="1d",
                start=self.start,
                end=self.end,
            )


class YahooContractTests(TransportAdapterContract, TestCase):
    provider_name = "yahoo"
    timeframe = "1d"

    @staticmethod
    def yahoo_timestamp(year, month, day, hour=14, minute=30):
        # Yahoo stamps US equity bars at the 09:30 ET market open (14:30 UTC).
        return int(
            datetime(
                year, month, day, hour, minute, tzinfo=dt_timezone.utc
            ).timestamp()
        )

    def chart_payload(self, timestamps, prices):
        return {
            "chart": {
                "result": [
                    {
                        "meta": {"exchangeName": "NMS", "instrumentType": "EQUITY"},
                        "timestamp": timestamps,
                        "indicators": {
                            "quote": [
                                {
                                    "open": [price for price in prices],
                                    "high": [None if price is None else price + 1 for price in prices],
                                    "low": [None if price is None else price - 1 for price in prices],
                                    "close": [None if price is None else price + Decimal("0.5") for price in prices],
                                    "volume": [None if price is None else 1000 for price in prices],
                                }
                            ]
                        },
                    }
                ],
                "error": None,
            }
        }

    def setUp(self):
        self.instrument = make_instrument(**EQUITY)
        self.start = utc(2025, 1, 2)
        self.end = utc(2025, 1, 6)
        self.expected_timestamps = [utc(2025, 1, 2), utc(2025, 1, 3), utc(2025, 1, 6)]
        # Out-of-window rows on both sides and out-of-order rows are all
        # returned by the provider and must be normalised and filtered.
        timestamps = [
            self.yahoo_timestamp(2025, 1, 1),
            self.yahoo_timestamp(2025, 1, 6),
            self.yahoo_timestamp(2025, 1, 2),
            self.yahoo_timestamp(2025, 1, 7),
            self.yahoo_timestamp(2025, 1, 3),
        ]
        prices = [Decimal("99"), Decimal("103"), Decimal("100"), Decimal("104"), Decimal("101.5")]
        self.payload = self.chart_payload(timestamps, prices)
        self.adapter = YahooFinanceAdapter(transport=lambda url: self.payload)
        self.failing_adapter = YahooFinanceAdapter(
            transport=self.raise_provider_error
        )
        self.bad_payload_adapter = YahooFinanceAdapter(
            transport=lambda url: {
                "chart": {
                    "result": None,
                    "error": {"code": "Not Found", "description": "No data found"},
                }
            }
        )

    @staticmethod
    def raise_provider_error(url):
        raise MarketDataProviderError("Yahoo Finance API returned HTTP 503.")

    def assert_instrument_scope(self):
        crypto = make_instrument()
        with self.assertRaises(ValueError):
            self.fetch(instrument=crypto)

    def test_request_url_uses_chart_symbol_interval_and_window(self):
        seen = []
        adapter = YahooFinanceAdapter(transport=lambda url: seen.append(url) or self.payload)
        self.fetch(adapter=adapter)
        self.assertEqual(len(seen), 1)
        self.assertIn("/v8/finance/chart/AAPL?", seen[0])
        self.assertIn("interval=1d", seen[0])
        self.assertIn("period1=", seen[0])
        self.assertIn("period2=", seen[0])

    def test_symbol_override_is_used_for_indices(self):
        instrument = make_instrument(
            symbol="SPX",
            name="S&P 500",
            market=Instrument.Market.INDEX,
            exchange="NYSEARCA",
            base_currency="",
            quote_currency="USD",
            metadata={"yahoo_symbol": "^GSPC"},
        )
        seen = []
        adapter = YahooFinanceAdapter(transport=lambda url: seen.append(url) or self.payload)
        adapter.fetch_candles(
            instrument=instrument,
            timeframe="1d",
            start=self.start,
            end=self.end,
        )
        self.assertIn("/v8/finance/chart/%5EGSPC?", seen[0])

    def test_weekly_and_monthly_bars_are_floored_to_the_utc_grid(self):
        weekly = self.chart_payload(
            [
                self.yahoo_timestamp(2025, 1, 2),  # Thursday -> Monday Jan 6? no, Dec 30
                self.yahoo_timestamp(2025, 1, 7),  # Tuesday -> Monday Jan 6
            ],
            [Decimal("100"), Decimal("110")],
        )
        adapter = YahooFinanceAdapter(transport=lambda url: weekly)
        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1w",
            start=utc(2024, 12, 30),
            end=utc(2025, 1, 12),
        )
        self.assertEqual(
            [record.timestamp for record in records],
            [utc(2024, 12, 30), utc(2025, 1, 6)],
        )

        monthly = self.chart_payload(
            [self.yahoo_timestamp(2025, 1, 15), self.yahoo_timestamp(2025, 2, 3)],
            [Decimal("100"), Decimal("110")],
        )
        adapter = YahooFinanceAdapter(transport=lambda url: monthly)
        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1mo",
            start=utc(2025, 1, 1),
            end=utc(2025, 2, 28),
        )
        self.assertEqual(
            [record.timestamp for record in records],
            [utc(2025, 1, 1), utc(2025, 2, 1)],
        )

    def test_rows_with_missing_prices_are_skipped(self):
        payload = self.chart_payload(
            [
                self.yahoo_timestamp(2025, 1, 2),
                self.yahoo_timestamp(2025, 1, 3),
            ],
            [None, Decimal("101")],
        )
        adapter = YahooFinanceAdapter(transport=lambda url: payload)
        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1d",
            start=utc(2025, 1, 2),
            end=utc(2025, 1, 6),
        )
        self.assertEqual([record.timestamp for record in records], [utc(2025, 1, 3)])

    def test_html_and_chart_errors_raise_provider_error(self):
        html_adapter = YahooFinanceAdapter(
            transport=lambda url: "<!DOCTYPE html><html>verify</html>"
        )
        with self.assertRaisesMessage(MarketDataProviderError, "HTML instead of JSON"):
            self.fetch(adapter=html_adapter)
        error_adapter = YahooFinanceAdapter(
            transport=lambda url: {
                "chart": {
                    "result": None,
                    "error": {"code": "Not Found", "description": "No data found"},
                }
            }
        )
        with self.assertRaisesMessage(MarketDataProviderError, "No data found"):
            self.fetch(adapter=error_adapter)


class CandleCsvContractTests(MarketDataAdapterContract, TestCase):
    provider_name = "csv"
    timeframe = "1h"

    # Rows arrive out of order, with out-of-window rows on both sides, and
    # one in-window row written with a non-UTC offset (+02:00).
    CSV_TEXT = (
        "timestamp,open,high,low,close,volume\n"
        "2025-01-05T23:00:00Z,99,100,98,99.5,10\n"
        "2025-01-06T02:00:00Z,102,103,101,102.5,12\n"
        "2025-01-06T00:00:00Z,100,101,99,100.5,11\n"
        "2025-01-06T03:00:00+02:00,101,102,100,101.5,13\n"
        "2025-01-06T03:00:00Z,103,104,102,103.5,14\n"
    )

    def setUp(self):
        self.instrument = make_instrument()
        self.start = utc(2025, 1, 6, 0)
        self.end = utc(2025, 1, 6, 2)
        self.expected_timestamps = [utc(2025, 1, 6, 0), utc(2025, 1, 6, 1), utc(2025, 1, 6, 2)]
        self.adapter = CandleCSVAdapter(self.CSV_TEXT)

    def test_last_row_wins_for_a_repeated_timestamp(self):
        text = (
            "timestamp,open,high,low,close\n"
            "2025-01-06T00:00:00Z,100,101,99,100.5\n"
            "2025-01-06T00:00:00Z,100,102,99,101.5\n"
        )
        adapter = CandleCSVAdapter(text)
        records = self.fetch(adapter=adapter)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].close, Decimal("101.5"))

    def assert_instrument_scope(self):
        # The CSV reader is provider neutral: it serves any instrument.
        equity = make_instrument(**EQUITY)
        records = self.fetch(instrument=equity)
        self.assertEqual([r.timestamp for r in records], list(self.expected_timestamps))