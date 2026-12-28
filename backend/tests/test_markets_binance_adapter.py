"""Tests for the Binance Spot adapter.

Every test uses saved sample responses from ``tests/fixtures/binance``. The
tests never make a network call: the fixture transport does not use urllib, and
urllib is patched to fail if it is touched.
"""

import io
import json
import urllib.error
import urllib.parse
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from apps.markets.adapters.binance import (
    BinanceSpotAdapter,
    MarketDataProviderError,
    _datetime_to_ms,
    _http_get_json,
)
from apps.markets.ingestion import ingest_from_adapter
from apps.markets.models import Candle, Instrument

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "binance"


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_instrument(**overrides) -> Instrument:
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


def utc(year, month, day, hour=0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=dt_timezone.utc)


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class BinanceAdapterTestCase(TestCase):
    """Base class: fails the test if any code reaches urllib."""

    def setUp(self):
        self.instrument = make_instrument()
        self.start = utc(2025, 1, 1, 0)
        self.end = utc(2025, 1, 1, 5)
        self.patcher = patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            side_effect=AssertionError("network call in test"),
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def fixture_transport(self, mapping):
        """Return a transport that answers URLs with saved fixture JSON.

        ``mapping`` maps a query value to a fixture file name, for example
        ``{1735689600000: "klines_btcusdt_1h_page1.json"}`` keyed on startTime.
        """
        requested: list[str] = []

        def transport(url: str):
            requested.append(url)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            start_time = int(query["startTime"][0])
            return load_fixture(mapping[start_time])

        transport.requested = requested
        return transport

    def paged_adapter(self) -> BinanceSpotAdapter:
        transport = self.fixture_transport(
            {
                _datetime_to_ms(self.start): "klines_btcusdt_1h_page1.json",
                _datetime_to_ms(utc(2025, 1, 1, 3)): "klines_btcusdt_1h_page2.json",
            }
        )
        self.transport = transport
        return BinanceSpotAdapter(transport=transport, page_limit=3)


class BinanceFetchTests(BinanceAdapterTestCase):
    def test_default_base_url_can_be_overridden_by_setting(self):
        with self.settings(BINANCE_API_BASE_URL="https://data-api.binance.vision/"):
            self.assertEqual(
                BinanceSpotAdapter().base_url, "https://data-api.binance.vision"
            )
            self.assertEqual(
                BinanceSpotAdapter(base_url="https://api.binance.test").base_url,
                "https://api.binance.test",
            )

    def test_fetches_candles_from_saved_response(self):
        adapter = BinanceSpotAdapter(
            transport=self.fixture_transport(
                {_datetime_to_ms(self.start): "klines_btcusdt_1h_page1.json"}
            )
        )

        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
        )

        self.assertEqual(len(records), 3)
        first = records[0]
        self.assertEqual(first.timestamp, utc(2025, 1, 1, 0))
        self.assertEqual(first.open, Decimal("93450.00000000"))
        self.assertEqual(first.high, Decimal("93800.00000000"))
        self.assertEqual(first.low, Decimal("93100.00000000"))
        self.assertEqual(first.close, Decimal("93720.50000000"))
        self.assertEqual(first.volume, Decimal("1234.56789000"))
        self.assertIsInstance(first.close, Decimal)
        self.assertEqual(records[2].timestamp, utc(2025, 1, 1, 2))
        self.assertEqual(records[2].close, Decimal("94075.25000000"))

    def test_request_url_has_expected_parameters(self):
        transport = self.fixture_transport(
            {_datetime_to_ms(self.start): "klines_btcusdt_1h_page1.json"}
        )
        adapter = BinanceSpotAdapter(base_url="https://api.binance.test/", transport=transport)

        adapter.fetch_candles(
            instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
        )

        url = transport.requested[0]
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "api.binance.test")
        self.assertEqual(parsed.path, "/api/v3/klines")
        self.assertEqual(query["symbol"], ["BTCUSDT"])
        self.assertEqual(query["interval"], ["1h"])
        self.assertEqual(query["startTime"], [str(_datetime_to_ms(self.start))])
        self.assertEqual(query["endTime"], [str(_datetime_to_ms(self.end))])
        self.assertEqual(query["limit"], ["1000"])

    def test_follows_pagination_until_short_page(self):
        adapter = self.paged_adapter()

        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=utc(2025, 1, 2, 0),
        )

        self.assertEqual(len(records), 5)
        self.assertEqual(
            [record.timestamp for record in records],
            [
                utc(2025, 1, 1, 0),
                utc(2025, 1, 1, 1),
                utc(2025, 1, 1, 2),
                utc(2025, 1, 1, 3),
                utc(2025, 1, 1, 4),
            ],
        )
        self.assertEqual(len(self.transport.requested), 2)
        second_url = urllib.parse.urlparse(self.transport.requested[1])
        second_query = urllib.parse.parse_qs(second_url.query)
        # The second page starts right after the last closeTime of page 1.
        self.assertEqual(second_query["startTime"], [str(_datetime_to_ms(utc(2025, 1, 1, 3)))])

    def test_pagination_stops_when_window_is_covered(self):
        adapter = self.paged_adapter()

        records = adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=utc(2025, 1, 1, 2),
        )

        self.assertEqual(len(records), 3)
        self.assertEqual(len(self.transport.requested), 1)

    def test_empty_response_returns_no_records(self):
        adapter = BinanceSpotAdapter(transport=lambda url: [])

        records = adapter.fetch_candles(
            instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
        )

        self.assertEqual(records, [])

    def test_month_timeframe_maps_to_binance_1M(self):
        requested: list[str] = []

        def transport(url: str):
            requested.append(url)
            return []

        adapter = BinanceSpotAdapter(transport=transport)

        adapter.fetch_candles(
            instrument=self.instrument,
            timeframe="1mo",
            start=utc(2025, 1, 1, 0),
            end=utc(2025, 3, 1, 0),
        )

        query = urllib.parse.parse_qs(urllib.parse.urlparse(requested[0]).query)
        self.assertEqual(query["interval"], ["1M"])

    def test_ingest_from_binance_adapter_writes_candles(self):
        adapter = self.paged_adapter()

        result = ingest_from_adapter(
            adapter=adapter,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=utc(2025, 1, 2, 0),
        )

        self.assertEqual(result.inserted, 5)
        self.assertEqual(result.rejected, [])
        self.assertEqual(Candle.objects.filter(instrument=self.instrument).count(), 5)
        candle = Candle.objects.get(instrument=self.instrument, timestamp=utc(2025, 1, 1, 4))
        self.assertEqual(candle.close, Decimal("94100.00000000"))
        self.assertEqual(candle.volume, Decimal("800.25000000"))


class BinanceInputValidationTests(BinanceAdapterTestCase):
    def make_adapter(self, transport=None) -> BinanceSpotAdapter:
        return BinanceSpotAdapter(transport=transport or (lambda url: []))

    def test_unknown_timeframe_raises(self):
        with self.assertRaises(ValueError):
            self.make_adapter().fetch_candles(
                instrument=self.instrument, timeframe="2h", start=self.start, end=self.end
            )

    def test_non_binance_instrument_raises(self):
        other = make_instrument(
            symbol="AAPL",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )

        with self.assertRaises(ValueError):
            self.make_adapter().fetch_candles(
                instrument=other, timeframe="1h", start=self.start, end=self.end
            )

    def test_naive_start_or_end_raises(self):
        naive = datetime(2025, 1, 1)
        with self.assertRaises(ValueError):
            self.make_adapter().fetch_candles(
                instrument=self.instrument, timeframe="1h", start=naive, end=self.end
            )
        with self.assertRaises(ValueError):
            self.make_adapter().fetch_candles(
                instrument=self.instrument, timeframe="1h", start=self.start, end=naive
            )

    def test_end_before_start_raises(self):
        with self.assertRaises(ValueError):
            self.make_adapter().fetch_candles(
                instrument=self.instrument,
                timeframe="1h",
                start=utc(2025, 1, 2, 0),
                end=utc(2025, 1, 1, 0),
            )

    def test_page_limit_out_of_range_raises(self):
        with self.assertRaises(ValueError):
            BinanceSpotAdapter(transport=lambda url: [], page_limit=0)
        with self.assertRaises(ValueError):
            BinanceSpotAdapter(transport=lambda url: [], page_limit=1001)


class BinanceErrorHandlingTests(BinanceAdapterTestCase):
    def test_error_payload_raises_provider_error(self):
        adapter = BinanceSpotAdapter(transport=lambda url: load_fixture("error_400.json"))

        with self.assertRaises(MarketDataProviderError) as ctx:
            adapter.fetch_candles(
                instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
            )
        self.assertIn("Invalid symbol", str(ctx.exception))
        self.assertIn("-1121", str(ctx.exception))

    def test_unexpected_payload_raises_provider_error(self):
        adapter = BinanceSpotAdapter(transport=lambda url: "not a list")

        with self.assertRaises(MarketDataProviderError):
            adapter.fetch_candles(
                instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
            )

    def test_malformed_row_raises_provider_error(self):
        adapter = BinanceSpotAdapter(transport=lambda url: [[1735689600000, "1"]])

        with self.assertRaises(MarketDataProviderError) as ctx:
            adapter.fetch_candles(
                instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
            )
        self.assertIn("row 0", str(ctx.exception))

    def test_non_numeric_row_raises_provider_error(self):
        row = load_fixture("klines_btcusdt_1h_page1.json")[0]
        row[4] = "not-a-number"
        adapter = BinanceSpotAdapter(transport=lambda url: [row])

        with self.assertRaises(MarketDataProviderError):
            adapter.fetch_candles(
                instrument=self.instrument, timeframe="1h", start=self.start, end=self.end
            )

    def test_endless_pagination_raises_provider_error(self):
        def transport(url: str):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            # Always return a full page of 3 rows, one hour apart, moving forward.
            start_ms = int(query["startTime"][0])
            rows = []
            for step in range(3):
                open_ms = start_ms + step * 3600000
                rows.append([open_ms, "100", "110", "90", "105", "1", open_ms + 3599999])
            return rows

        adapter = BinanceSpotAdapter(transport=transport, page_limit=3)

        with self.assertRaises(MarketDataProviderError) as ctx:
            adapter.fetch_candles(
                instrument=self.instrument,
                timeframe="1h",
                start=self.start,
                end=utc(2030, 1, 1, 0),
            )
        self.assertIn("pagination", str(ctx.exception))


class BinanceDefaultTransportTests(BinanceAdapterTestCase):
    """Tests for the urllib transport. urlopen is replaced with a fake."""

    def setUp(self):
        super().setUp()
        self.patcher.stop()

    def test_http_get_json_returns_parsed_response(self):
        body = (FIXTURES / "klines_btcusdt_1h_page1.json").read_bytes()
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            return_value=FakeResponse(body),
        ) as mocked:
            payload = _http_get_json("https://api.binance.test/api/v3/klines?symbol=BTCUSDT")

        self.assertEqual(payload, load_fixture("klines_btcusdt_1h_page1.json"))
        self.assertEqual(mocked.call_count, 1)
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.binance.test/api/v3/klines?symbol=BTCUSDT")
        self.assertEqual(request.get_header("Accept"), "application/json")

    def test_http_error_raises_provider_error_with_api_message(self):
        body = (FIXTURES / "error_400.json").read_bytes()
        error = urllib.error.HTTPError(
            "https://api.binance.test/api/v3/klines",
            400,
            "Bad Request",
            None,
            io.BytesIO(body),
        )
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            side_effect=error,
        ):
            with self.assertRaises(MarketDataProviderError) as ctx:
                _http_get_json("https://api.binance.test/api/v3/klines")

        self.assertIn("HTTP 400", str(ctx.exception))
        self.assertIn("Invalid symbol", str(ctx.exception))

    def test_http_451_reports_region_block_and_market_data_host(self):
        error = urllib.error.HTTPError(
            "https://api.binance.test/api/v3/klines",
            451,
            "Unavailable For Legal Reasons",
            None,
            io.BytesIO(b""),
        )
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            side_effect=error,
        ):
            with self.assertRaises(MarketDataProviderError) as ctx:
                _http_get_json("https://api.binance.test/api/v3/klines")

        message = str(ctx.exception)
        self.assertIn("HTTP 451", message)
        self.assertIn("not available from this server's location", message)
        self.assertIn("https://data-api.binance.vision", message)

    def test_network_error_raises_provider_error(self):
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            side_effect=urllib.error.URLError("name resolution failed"),
        ):
            with self.assertRaises(MarketDataProviderError) as ctx:
                _http_get_json("https://api.binance.test/api/v3/klines")

        self.assertIn("Cannot reach Binance API", str(ctx.exception))

    def test_invalid_json_raises_provider_error(self):
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            return_value=FakeResponse(b"<html>maintenance</html>"),
        ):
            with self.assertRaises(MarketDataProviderError) as ctx:
                _http_get_json("https://api.binance.test/api/v3/klines")

        self.assertIn("invalid JSON", str(ctx.exception))

    def test_adapter_uses_default_urllib_transport(self):
        body = (FIXTURES / "klines_btcusdt_1h_page1.json").read_bytes()
        with patch(
            "apps.markets.adapters.binance.urllib.request.urlopen",
            return_value=FakeResponse(body),
        ):
            records = BinanceSpotAdapter().fetch_candles(
                instrument=self.instrument,
                timeframe="1h",
                start=self.start,
                end=self.end,
            )

        self.assertEqual(len(records), 3)
        self.assertEqual(records[0].timestamp, utc(2025, 1, 1, 0))
