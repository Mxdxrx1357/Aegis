"""Binance Spot market data adapter.

Fetches public klines (candles) from the Binance Spot REST API:
``GET /api/v3/klines``. Public market data needs no API key.

The HTTP layer is injectable. ``transport`` takes a full URL and returns the
parsed JSON body. Tests pass a transport that reads saved sample responses, so
no test makes a network call. The default transport uses ``urllib.request``.

Klines are returned oldest first. Each row is:
``[openTime, open, high, low, close, volume, closeTime, ...]`` with times in
milliseconds since 1970-01-01 UTC and numbers as strings.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from django.conf import settings

from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument

from .base import ProviderCapabilities

DEFAULT_BASE_URL = "https://api.binance.com"
# Binance answers HTTP 451 from regions it does not serve. Public market data
# is still available from this market-data-only host, selectable through the
# BINANCE_API_BASE_URL setting.
MARKET_DATA_BASE_URL = "https://data-api.binance.vision"
KLINES_PATH = "/api/v3/klines"
MAX_LIMIT = 1000
# Safety stop for pagination. 200 pages of 1000 bars is far more than any
# normal backtest window and protects against a provider that never ends.
MAX_PAGES = 200

# Aegis timeframe -> Binance kline interval.
INTERVALS = {
    Candle.Timeframe.M1: "1m",
    Candle.Timeframe.M5: "5m",
    Candle.Timeframe.M15: "15m",
    Candle.Timeframe.M30: "30m",
    Candle.Timeframe.H1: "1h",
    Candle.Timeframe.H4: "4h",
    Candle.Timeframe.D1: "1d",
    Candle.Timeframe.W1: "1w",
    Candle.Timeframe.MN1: "1M",
}

_EPOCH = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)

Transport = Callable[[str], object]


class MarketDataProviderError(RuntimeError):
    """The provider refused the request or returned an unusable answer."""


def _ms_to_datetime(milliseconds: int) -> datetime:
    return _EPOCH + timedelta(milliseconds=milliseconds)


def _datetime_to_ms(value: datetime) -> int:
    return int((value - _EPOCH) / timedelta(milliseconds=1))


def _http_get_json(url: str, *, timeout: float = 15.0) -> object:
    """Default transport: one HTTP GET with urllib, parsed JSON returned."""
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "aegis-market-data/0.1",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 451:
            raise MarketDataProviderError(
                "Binance API returned HTTP 451: Binance is not available from "
                "this server's location. For public market data, set "
                f"BINANCE_API_BASE_URL={MARKET_DATA_BASE_URL}."
            ) from exc
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except (ValueError, OSError, UnicodeDecodeError):
            payload = None
        if isinstance(payload, dict) and "msg" in payload:
            detail = f" ({payload.get('code')}: {payload.get('msg')})"
        raise MarketDataProviderError(f"Binance API returned HTTP {exc.code}{detail}.") from exc
    except urllib.error.URLError as exc:
        raise MarketDataProviderError(f"Cannot reach Binance API: {exc.reason}.") from exc

    try:
        return json.loads(body)
    except ValueError as exc:
        raise MarketDataProviderError("Binance API returned invalid JSON.") from exc


class BinanceSpotAdapter:
    """Market data adapter for the Binance Spot REST API.

    Implements ``MarketDataAdapter``. One call to ``fetch_candles`` may make
    several requests: Binance returns at most 1000 bars per request, so the
    adapter follows the response with the next ``startTime`` until the window
    is covered.
    """

    provider_name = "binance"
    capabilities = ProviderCapabilities(
        markets=frozenset({Instrument.Market.CRYPTO}),
        timeframes=frozenset(INTERVALS),
        exchanges=frozenset({"BINANCE"}),
    )

    def __init__(
        self,
        *,
        base_url: str | None = None,
        transport: Transport | None = None,
        timeout: float = 15.0,
        page_limit: int = MAX_LIMIT,
    ):
        if not 1 <= page_limit <= MAX_LIMIT:
            raise ValueError(f"page_limit must be between 1 and {MAX_LIMIT}")
        if base_url is None:
            base_url = getattr(settings, "BINANCE_API_BASE_URL", "") or DEFAULT_BASE_URL
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.page_limit = page_limit
        self._transport: Transport = transport or self._default_transport

    def _default_transport(self, url: str) -> object:
        return _http_get_json(url, timeout=self.timeout)

    def fetch_candles(
        self,
        *,
        instrument: Instrument,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]:
        """Return candles for ``instrument`` between ``start`` and ``end`` (UTC).

        ``start`` and ``end`` are inclusive bounds on the bar open time and
        must be timezone-aware. Rows come back oldest first.
        """
        if timeframe not in INTERVALS:
            raise ValueError(f"Unknown timeframe: {timeframe!r}")
        if (instrument.exchange or "").upper() != "BINANCE":
            raise ValueError(
                "BinanceSpotAdapter supports only instruments on the BINANCE exchange."
            )
        if not instrument.symbol:
            raise ValueError("Instrument symbol is empty.")
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        if end < start:
            raise ValueError("end must not be before start")

        interval = INTERVALS[timeframe]
        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        end_ms = _datetime_to_ms(end_utc)
        cursor = _datetime_to_ms(start_utc)

        records: list[CandleRecord] = []
        for _ in range(MAX_PAGES):
            url = self._klines_url(
                symbol=instrument.symbol,
                interval=interval,
                start_ms=cursor,
                end_ms=end_ms,
                limit=self.page_limit,
            )
            rows = self._request_klines(url)
            if not rows:
                break

            for index, row in enumerate(rows):
                record, close_ms = self._row_to_record(row, index)
                # The provider normally honours the window; drop any row
                # outside it so every adapter returns the same window.
                if record.timestamp < start_utc or record.timestamp > end_utc:
                    continue
                records.append(record)
            next_cursor = close_ms + 1

            # A short page means no more bars are available for the window.
            if len(rows) < self.page_limit:
                break
            if next_cursor <= cursor or next_cursor > end_ms:
                break
            cursor = next_cursor
        else:
            raise MarketDataProviderError(
                f"Binance pagination did not finish within {MAX_PAGES} pages."
            )

        records.sort(key=lambda item: item.timestamp)
        return records

    def _klines_url(
        self,
        *,
        symbol: str,
        interval: str,
        start_ms: int,
        end_ms: int,
        limit: int,
    ) -> str:
        query = urllib.parse.urlencode(
            {
                "symbol": symbol,
                "interval": interval,
                "startTime": start_ms,
                "endTime": end_ms,
                "limit": limit,
            }
        )
        return f"{self.base_url}{KLINES_PATH}?{query}"

    def _request_klines(self, url: str) -> list:
        payload = self._transport(url)
        if isinstance(payload, dict):
            # Binance sends errors as {"code": -1121, "msg": "Invalid symbol."}.
            raise MarketDataProviderError(
                f"Binance API error {payload.get('code')}: {payload.get('msg')}"
            )
        if not isinstance(payload, list):
            raise MarketDataProviderError("Binance API returned an unexpected payload.")
        return payload

    @staticmethod
    def _row_to_record(row: object, index: int) -> tuple[CandleRecord, int]:
        if not isinstance(row, list) or len(row) < 7:
            raise MarketDataProviderError(f"Binance kline row {index} is malformed.")
        try:
            open_ms = int(row[0])
            close_ms = int(row[6])
            prices = [Decimal(str(value)) for value in row[1:6]]
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise MarketDataProviderError(f"Binance kline row {index} has invalid values.") from exc

        open_price, high, low, close, volume = prices
        record = CandleRecord(
            timestamp=_ms_to_datetime(open_ms),
            open=open_price,
            high=high,
            low=low,
            close=close,
            volume=volume,
        )
        return record, close_ms
