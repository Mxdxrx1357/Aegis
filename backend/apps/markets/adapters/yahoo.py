"""Yahoo Finance chart API adapter for equities, ETFs and indices.

Fetches daily, weekly and monthly OHLCV bars from the public Yahoo Finance
chart endpoint (``/v8/finance/chart/{symbol}``). The endpoint needs no API
key. The HTTP layer is injectable like the Binance, Kraken and Stooq
adapters: ``transport`` takes a full URL and returns the parsed JSON body.

Yahoo timestamps are epoch seconds at the market open of each bar (for
example 14:30 UTC for US equities), so the adapter floors every row to the
UTC start of its timeframe bar (00:00 UTC for ``1d``, Monday 00:00 UTC for
``1w``, day 1 for ``1mo``) before window filtering. Rows with missing prices
(halts or placeholders) are skipped; malformed payloads raise
:class:`MarketDataProviderError`.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from apps.markets.ingestion import CandleRecord, floor_to_timeframe
from apps.markets.models import Candle, Instrument

from .base import ProviderCapabilities
from .binance import MarketDataProviderError

DEFAULT_BASE_URL = "https://query1.finance.yahoo.com"
CHART_PATH = "/v8/finance/chart/"

# Aegis timeframe -> Yahoo chart interval code, plus how far past the window
# end to request so the bar containing ``end`` is returned.
INTERVALS = {
    Candle.Timeframe.D1: ("1d", timedelta(days=2)),
    Candle.Timeframe.W1: ("1wk", timedelta(days=8)),
    Candle.Timeframe.MN1: ("1mo", timedelta(days=32)),
}

# Exchanges that need a Yahoo suffix. US listings use the plain ticker.
EXCHANGE_SUFFIXES = {
    "LSE": ".L",
    "XETRA": ".DE",
    "WSE": ".WA",
    "TSE": ".T",
}

Transport = Callable[[str], object]


def _http_get_json(url: str, *, timeout: float = 15.0) -> object:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (compatible; aegis-market-data/0.1)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise MarketDataProviderError(
            f"Yahoo Finance API returned HTTP {exc.code}."
        ) from exc
    except urllib.error.URLError as exc:
        raise MarketDataProviderError(
            f"Cannot reach Yahoo Finance API: {exc.reason}."
        ) from exc

    text = body.strip()
    if not text:
        raise MarketDataProviderError("Yahoo Finance API returned an empty response.")
    if text.startswith("<"):
        raise MarketDataProviderError(
            "Yahoo Finance API returned HTML instead of JSON "
            "(browser verification or error page)."
        )
    try:
        return json.loads(text)
    except ValueError as exc:
        raise MarketDataProviderError(
            "Yahoo Finance API returned invalid JSON."
        ) from exc


class YahooFinanceAdapter:
    """Market data adapter for the public Yahoo Finance chart API."""

    provider_name = "yahoo"
    supports_failover = True
    capabilities = ProviderCapabilities(
        markets=frozenset(
            {
                Instrument.Market.EQUITY,
                Instrument.Market.ETF,
                Instrument.Market.INDEX,
            }
        ),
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
        if timeframe not in INTERVALS:
            raise ValueError(f"Yahoo Finance does not support timeframe {timeframe!r}.")
        if instrument.market not in {
            Instrument.Market.EQUITY,
            Instrument.Market.ETF,
            Instrument.Market.INDEX,
        }:
            raise ValueError(
                "YahooFinanceAdapter supports equities, ETFs and indices only."
            )
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        if end < start:
            raise ValueError("end must not be before start")

        url = self._build_url(
            symbol=self._yahoo_symbol(instrument),
            timeframe=timeframe,
            start=start,
            end=end,
        )
        payload = self._transport(url)
        return self._parse_payload(payload, timeframe=timeframe, start=start, end=end)

    def _yahoo_symbol(self, instrument: Instrument) -> str:
        override = (instrument.metadata or {}).get("yahoo_symbol")
        if override:
            return str(override).strip()
        symbol = (instrument.symbol or "").strip().upper()
        if symbol.startswith("^"):
            return symbol
        suffix = EXCHANGE_SUFFIXES.get(
            (instrument.exchange or "").strip().upper(), ""
        )
        return f"{symbol}{suffix}"

    def _build_url(
        self,
        *,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> str:
        interval, tail = INTERVALS[timeframe]
        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        query = urllib.parse.urlencode(
            {
                "interval": interval,
                "period1": int(start_utc.timestamp()),
                "period2": int((end_utc + tail).timestamp()),
            }
        )
        encoded = urllib.parse.quote(symbol, safe="=.-")
        return f"{self.base_url}{CHART_PATH}{encoded}?{query}"

    def _parse_payload(
        self,
        payload,
        *,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]:
        if isinstance(payload, (bytes, bytearray)):
            try:
                payload = payload.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise MarketDataProviderError(
                    "Yahoo Finance API returned an unusable response."
                ) from exc
        if isinstance(payload, str):
            text = payload.strip()
            if not text:
                raise MarketDataProviderError(
                    "Yahoo Finance API returned an empty response."
                )
            if text.startswith("<"):
                raise MarketDataProviderError(
                    "Yahoo Finance API returned HTML instead of JSON "
                    "(browser verification or error page)."
                )
            try:
                payload = json.loads(text)
            except ValueError as exc:
                raise MarketDataProviderError(
                    "Yahoo Finance API returned invalid JSON."
                ) from exc
        if not isinstance(payload, dict):
            raise MarketDataProviderError(
                "Yahoo Finance API returned a malformed chart payload."
            )

        chart = payload.get("chart")
        if not isinstance(chart, dict):
            raise MarketDataProviderError(
                "Yahoo Finance API returned a malformed chart payload."
            )
        error = chart.get("error")
        if error:
            if isinstance(error, dict):
                detail = error.get("description") or error.get("code") or "unknown error"
            else:
                detail = str(error)
            raise MarketDataProviderError(
                f"Yahoo Finance API returned an error: {str(detail)[:200]}"
            )

        results = chart.get("result")
        if not isinstance(results, list) or not results:
            raise MarketDataProviderError(
                "Yahoo Finance API returned no chart result."
            )
        result = results[0]
        if not isinstance(result, dict):
            raise MarketDataProviderError(
                "Yahoo Finance API returned a malformed chart result."
            )

        timestamps = result.get("timestamp")
        if timestamps is None:
            return []
        if not isinstance(timestamps, list):
            raise MarketDataProviderError(
                "Yahoo Finance API returned malformed timestamps."
            )

        indicators = result.get("indicators")
        quote = None
        if isinstance(indicators, dict):
            quotes = indicators.get("quote")
            if isinstance(quotes, list) and quotes:
                quote = quotes[0]
        if not isinstance(quote, dict):
            raise MarketDataProviderError(
                "Yahoo Finance API returned no quote data."
            )

        series = {}
        for field in ("open", "high", "low", "close"):
            values = quote.get(field)
            if not isinstance(values, list) or len(values) != len(timestamps):
                raise MarketDataProviderError(
                    "Yahoo Finance API returned a malformed chart payload."
                )
            series[field] = values
        volume = quote.get("volume")
        if not isinstance(volume, list) or len(volume) != len(timestamps):
            volume = [None] * len(timestamps)

        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        by_timestamp: dict[datetime, CandleRecord] = {}
        for index, raw_timestamp in enumerate(timestamps):
            raw_values = [series[field][index] for field in ("open", "high", "low", "close")]
            if any(value is None for value in raw_values):
                # Yahoo keeps placeholders for halted or non-trading sessions.
                continue
            try:
                if isinstance(raw_timestamp, bool) or not isinstance(
                    raw_timestamp, (int, float)
                ):
                    raise ValueError("timestamp is not numeric")
                moment = datetime.fromtimestamp(raw_timestamp, tz=dt_timezone.utc)
                timestamp = floor_to_timeframe(moment, timeframe)
                open_price = Decimal(str(raw_values[0]))
                high = Decimal(str(raw_values[1]))
                low = Decimal(str(raw_values[2]))
                close = Decimal(str(raw_values[3]))
                raw_volume = volume[index]
                bar_volume = (
                    Decimal("0")
                    if raw_volume is None
                    else Decimal(str(raw_volume))
                )
            except (InvalidOperation, ValueError, OverflowError, OSError) as exc:
                raise MarketDataProviderError(
                    f"Yahoo Finance chart row {index} is malformed."
                ) from exc

            if timestamp < start_utc or timestamp > end_utc:
                continue
            by_timestamp[timestamp] = CandleRecord(
                timestamp=timestamp,
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=bar_volume,
            )

        return [by_timestamp[key] for key in sorted(by_timestamp)]


# Aliases for callers that use a shorter name.
YahooAdapter = YahooFinanceAdapter