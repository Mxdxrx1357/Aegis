"""API tests for instruments and historical candles."""

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument

PASSWORD = "Vault-9-River-2026!"


def utc(day, hour=0):
    return datetime(2025, 1, day, hour, tzinfo=dt_timezone.utc)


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


def make_candle(instrument, timestamp, **overrides):
    data = {
        "instrument": instrument,
        "timeframe": "1h",
        "timestamp": timestamp,
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("12.5"),
    }
    data.update(overrides)
    return Candle.objects.create(**data)


class MarketsApiTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="trader@example.com", password=PASSWORD)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.btc = make_instrument()
        self.aapl = make_instrument(
            symbol="AAPL",
            name="Apple Inc.",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )

    def tearDown(self):
        cache.clear()


class InstrumentApiTests(MarketsApiTestCase):
    def test_list_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(reverse("markets:instrument-list"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_returns_instruments_with_string_decimals(self):
        response = self.client.get(reverse("markets:instrument-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)
        results = response.data["results"]
        self.assertEqual([item["symbol"] for item in results], ["BTCUSDT", "AAPL"])
        btc = results[0]
        self.assertEqual(btc["id"], str(self.btc.id))
        self.assertEqual(Decimal(btc["tick_size"]), Decimal("0.01"))
        self.assertEqual(Decimal(btc["lot_size"]), Decimal("0.001"))
        self.assertEqual(btc["quote_currency"], "USDT")

    def test_list_reports_timeframes_each_provider_can_serve(self):
        response = self.client.get(reverse("markets:instrument-list"))

        results = {item["symbol"]: item for item in response.data["results"]}
        # Crypto pairs have intraday and daily providers.
        self.assertIn("1h", results["BTCUSDT"]["available_timeframes"])
        self.assertIn("1d", results["BTCUSDT"]["available_timeframes"])
        # The equities providers only return daily bars, so intraday
        # timeframes are not advertised for stocks.
        self.assertIn("1d", results["AAPL"]["available_timeframes"])
        self.assertNotIn("1h", results["AAPL"]["available_timeframes"])
        self.assertNotIn("5m", results["AAPL"]["available_timeframes"])

    def test_available_timeframes_is_empty_without_a_provider(self):
        make_instrument(
            symbol="EURUSD",
            name="Euro / US Dollar",
            market=Instrument.Market.FOREX,
            exchange="AEGIS",
        )

        response = self.client.get(reverse("markets:instrument-list"))

        results = {item["symbol"]: item for item in response.data["results"]}
        self.assertEqual(results["EURUSD"]["available_timeframes"], [])

    def test_list_filters_by_market(self):
        response = self.client.get(reverse("markets:instrument-list"), {"market": "crypto"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["symbol"] for item in response.data["results"]], ["BTCUSDT"])

    def test_list_rejects_unknown_market(self):
        response = self.client.get(reverse("markets:instrument-list"), {"market": "bonds"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("market", response.data)

    def test_list_filters_by_exchange(self):
        response = self.client.get(reverse("markets:instrument-list"), {"exchange": "nasdaq"})

        self.assertEqual([item["symbol"] for item in response.data["results"]], ["AAPL"])

    def test_list_searches_symbol_and_name(self):
        by_symbol = self.client.get(reverse("markets:instrument-list"), {"search": "btc"})
        by_name = self.client.get(reverse("markets:instrument-list"), {"search": "apple"})

        self.assertEqual([item["symbol"] for item in by_symbol.data["results"]], ["BTCUSDT"])
        self.assertEqual([item["symbol"] for item in by_name.data["results"]], ["AAPL"])

    def test_detail_returns_instrument(self):
        response = self.client.get(
            reverse("markets:instrument-detail", kwargs={"pk": self.btc.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["symbol"], "BTCUSDT")

    def test_detail_unknown_instrument_returns_404(self):
        response = self.client.get(
            reverse(
                "markets:instrument-detail",
                kwargs={"pk": "00000000-0000-0000-0000-000000000000"},
            )
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_detail_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse("markets:instrument-detail", kwargs={"pk": self.btc.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class CandleApiTests(MarketsApiTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("markets:candle-list", kwargs={"pk": self.btc.pk})
        make_candle(self.btc, utc(1, 12))
        make_candle(self.btc, utc(1, 13), close=Decimal("106"))
        make_candle(self.btc, utc(1, 14), close=Decimal("107"))
        make_candle(self.btc, utc(1, 12), timeframe="1d")

    def test_candles_require_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(self.url, {"timeframe": "1h"})

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_timeframe_is_required(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("timeframe", response.data)

    def test_unknown_timeframe_returns_400(self):
        response = self.client.get(self.url, {"timeframe": "2h"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("timeframe", response.data)

    def test_returns_candles_oldest_first_for_timeframe(self):
        response = self.client.get(self.url, {"timeframe": "1h"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 3)
        self.assertEqual(
            [item["timestamp"] for item in response.data],
            ["2025-01-01T12:00:00Z", "2025-01-01T13:00:00Z", "2025-01-01T14:00:00Z"],
        )
        self.assertEqual(response.data[0]["timeframe"], "1h")
        self.assertEqual(response.data[0]["instrument_id"], str(self.btc.id))

    def test_prices_are_serialised_as_strings(self):
        response = self.client.get(self.url, {"timeframe": "1h"})

        candle = response.data[0]
        self.assertIsInstance(candle["open"], str)
        self.assertEqual(Decimal(candle["open"]), Decimal("100"))
        self.assertEqual(Decimal(candle["volume"]), Decimal("12.5"))

    def test_candle_response_includes_source_and_revision(self):
        make_candle(self.btc, utc(1, 15), source="binance", revision=3)

        response = self.client.get(self.url, {"timeframe": "1h"})

        by_timestamp = {item["timestamp"]: item for item in response.data}
        row = by_timestamp["2025-01-01T15:00:00Z"]
        self.assertEqual(row["source"], "binance")
        self.assertEqual(row["revision"], 3)
        self.assertEqual(response.data[0]["source"], "")
        self.assertEqual(response.data[0]["revision"], 1)

    def test_start_and_end_filter_range(self):
        response = self.client.get(
            self.url,
            {"timeframe": "1h", "start": "2025-01-01T13:00:00Z", "end": "2025-01-01T13:00:00Z"},
        )

        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["timestamp"], "2025-01-01T13:00:00Z")

    def test_datetime_with_offset_is_accepted(self):
        response = self.client.get(
            self.url,
            {"timeframe": "1h", "start": "2025-01-01T14:00:00+01:00"},
        )

        # 14:00+01:00 is 13:00 UTC.
        self.assertEqual(len(response.data), 2)
        self.assertEqual(response.data[0]["timestamp"], "2025-01-01T13:00:00Z")

    def test_naive_datetime_is_rejected(self):
        response = self.client.get(self.url, {"timeframe": "1h", "start": "2025-01-01T13:00:00"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("start", response.data)

    def test_bad_datetime_is_rejected(self):
        response = self.client.get(self.url, {"timeframe": "1h", "end": "yesterday"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("end", response.data)

    def test_limit_caps_number_of_rows(self):
        response = self.client.get(self.url, {"timeframe": "1h", "limit": 2})

        self.assertEqual(len(response.data), 2)

    def test_latest_returns_newest_candles_oldest_first(self):
        response = self.client.get(
            self.url, {"timeframe": "1h", "limit": 2, "latest": "true"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["timestamp"] for item in response.data],
            ["2025-01-01T13:00:00Z", "2025-01-01T14:00:00Z"],
        )

    def test_latest_still_respects_start_and_end(self):
        response = self.client.get(
            self.url,
            {
                "timeframe": "1h",
                "limit": 5,
                "latest": "1",
                "end": "2025-01-01T13:00:00Z",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["timestamp"] for item in response.data],
            ["2025-01-01T12:00:00Z", "2025-01-01T13:00:00Z"],
        )

    def test_bad_limit_is_rejected(self):
        for limit in ("abc", "0", "-1"):
            response = self.client.get(self.url, {"timeframe": "1h", "limit": limit})
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("limit", response.data)

    def test_limit_above_maximum_returns_at_most_maximum(self):
        response = self.client.get(self.url, {"timeframe": "1h", "limit": 100000})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 3)

    def test_other_instrument_candles_are_not_returned(self):
        make_candle(self.aapl, utc(1, 12))

        response = self.client.get(self.url, {"timeframe": "1h"})

        self.assertEqual(len(response.data), 3)

    def test_unknown_instrument_returns_404(self):
        response = self.client.get(
            reverse("markets:candle-list", kwargs={"pk": "00000000-0000-0000-0000-000000000000"}),
            {"timeframe": "1h"},
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
