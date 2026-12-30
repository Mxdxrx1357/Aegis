"""Kraken public OHLC market data adapter.

Kraken returns at most 720 recent bars for one pair. This adapter maps common
crypto symbols such as BTCUSDT and ETHUSDT to Kraken pair names and filters the
rows to the requested UTC window. The HTTP transport is injectable for tests.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument

from .base import ProviderCapabilities
from .binance import MarketDataProviderError

DEFAULT_BASE_URL = "https://api.kraken.com"
OHLC_PATH = "/0/public/OHLC"

INTERVALS = {
    Candle.Timeframe.M1: 1,
    Candle.Timeframe.M5: 5,
    Candle.Timeframe.M15: 15,
    Candle.Timeframe.M30: 30,
    Candle.Timeframe.H1: 60,
    Candle.Timeframe.H4: 240,
    Candle.Timeframe.D1: 1440,
    Candle.Timeframe.W1: 10080,
}

Transport = Callable[[str], object]


def kraken_pair(symbol: str) -> str:
    raw = (symbol or "").strip().upper()
    if raw.endswith("USDT"):
        raw = raw[:-4] + "USD"
    if raw.startswith("BTC"):
        raw = "XBT" + raw[3:]
    return raw


def _http_get_json(url: str, *, timeout: float = 15.0) -> object:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "aegis-market-data/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise MarketDataProviderError(f"Kraken API returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise MarketDataProviderError(f"Cannot reach Kraken API: {exc.reason}.") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise MarketDataProviderError("Kraken API returned invalid JSON.") from exc


class KrakenSpotAdapter:
    """Second market data provider for crypto instruments."""

    provider_name = "kraken"
    supports_failover = True
    capabilities = ProviderCapabilities(
        markets=frozenset({Instrument.Market.CRYPTO}),
        timeframes=frozenset(INTERVALS),
    )

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport | None = None,
        timeout: float = 15.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport or self._default_transport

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
        if timeframe not in INTERVALS:
            raise ValueError(f"Kraken does not support timeframe {timeframe!r}.")
        if instrument.market != Instrument.Market.CRYPTO:
            raise ValueError("KrakenSpotAdapter supports crypto instruments only.")
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        if end < start:
            raise ValueError("end must not be before start")
        pair = kraken_pair(instrument.symbol)
        query = urllib.parse.urlencode(
            {"pair": pair, "interval": INTERVALS[timeframe], "since": int(start.timestamp())}
        )
        payload = self._transport(f"{self.base_url}{OHLC_PATH}?{query}")
        if not isinstance(payload, dict):
            raise MarketDataProviderError("Kraken API returned an unexpected payload.")
        errors = payload.get("error") or []
        if errors:
            raise MarketDataProviderError(f"Kraken API error: {errors[0]}")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise MarketDataProviderError("Kraken API returned no result.")
        rows = next(
            (
                value
                for key, value in result.items()
                if key != "last" and isinstance(value, list)
            ),
            None,
        )
        if rows is None:
            raise MarketDataProviderError("Kraken API returned no OHLC rows.")
        records: list[CandleRecord] = []
        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        for index, row in enumerate(rows):
            if not isinstance(row, list) or len(row) < 7:
                raise MarketDataProviderError(f"Kraken OHLC row {index} is malformed.")
            try:
                timestamp = datetime.fromtimestamp(int(row[0]), tz=dt_timezone.utc)
                open_price = Decimal(str(row[1]))
                high = Decimal(str(row[2]))
                low = Decimal(str(row[3]))
                close = Decimal(str(row[4]))
                volume = Decimal(str(row[6]))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise MarketDataProviderError(
                    f"Kraken OHLC row {index} has invalid values."
                ) from exc
            if timestamp < start_utc or timestamp > end_utc:
                continue
            records.append(
                CandleRecord(
                    timestamp=timestamp,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                )
            )
        records.sort(key=lambda item: item.timestamp)
        return records
