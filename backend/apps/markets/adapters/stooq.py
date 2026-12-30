"""Stooq end-of-day market data adapter for equities, ETFs and indices.

Stooq publishes free daily (and weekly/monthly) OHLCV data as CSV. The
adapter maps an Aegis ``Instrument`` to a Stooq symbol and returns
``CandleRecord`` rows. The HTTP transport is injectable for tests, like the
Binance and Kraken adapters.
"""

from __future__ import annotations

import csv
import io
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

DEFAULT_BASE_URL = "https://stooq.com"
OHLC_PATH = "/q/d/l/"

# Aegis timeframe -> Stooq interval code.
INTERVALS = {
    Candle.Timeframe.D1: "d",
    Candle.Timeframe.W1: "w",
    Candle.Timeframe.MN1: "m",
}

EXCHANGE_SUFFIXES = {
    "NASDAQ": ".us",
    "NYSE": ".us",
    "AMEX": ".us",
    "NYSEARCA": ".us",
    "LSE": ".uk",
    "XETRA": ".de",
    "WSE": ".pl",
    "TSE": ".jp",
}

Transport = Callable[[str], str]


def _http_get_text(url: str, *, timeout: float = 15.0) -> str:
    request = urllib.request.Request(
        url,
        headers={"Accept": "text/csv", "User-Agent": "aegis-market-data/0.1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise MarketDataProviderError(f"Stooq API returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise MarketDataProviderError(f"Cannot reach Stooq API: {exc.reason}.") from exc


class StooqDailyAdapter:
    """Market data adapter for Stooq end-of-day CSV feeds."""

    provider_name = "stooq"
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
        suffix: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.suffix = suffix
        self._transport: Transport = transport or self._default_transport

    def _default_transport(self, url: str) -> str:
        return _http_get_text(url, timeout=self.timeout)

    def fetch_candles(
        self,
        *,
        instrument: Instrument,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]:
        if timeframe not in INTERVALS:
            raise ValueError(f"Stooq does not support timeframe {timeframe!r}.")
        if instrument.market not in {
            Instrument.Market.EQUITY,
            Instrument.Market.ETF,
            Instrument.Market.INDEX,
        }:
            raise ValueError("StooqDailyAdapter supports equities, ETFs and indices only.")
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        if end < start:
            raise ValueError("end must not be before start")

        symbol = self._stooq_symbol(instrument)
        url = self._build_url(symbol=symbol, interval=INTERVALS[timeframe])
        payload = self._transport(url)
        if not isinstance(payload, str):
            try:
                payload = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else str(payload)
            except Exception as exc:  # pragma: no cover
                raise MarketDataProviderError("Stooq API returned an unusable response.") from exc

        records = self._parse_csv(payload, start=start, end=end)
        records.sort(key=lambda item: item.timestamp)
        return records

    def _stooq_symbol(self, instrument: Instrument) -> str:
        override = (instrument.metadata or {}).get("stooq_symbol")
        if override:
            return str(override).strip().lower()
        symbol = (instrument.symbol or "").strip().lower()
        if self.suffix:
            suffix = self.suffix
        else:
            suffix = EXCHANGE_SUFFIXES.get((instrument.exchange or "").strip().upper(), ".us")
        return f"{symbol}{suffix}"

    def _build_url(self, *, symbol: str, interval: str) -> str:
        query = urllib.parse.urlencode({"s": symbol, "i": interval})
        return f"{self.base_url}{OHLC_PATH}?{query}"

    def _parse_csv(self, payload: str, *, start, end) -> list[CandleRecord]:
        text = payload.strip()
        if not text:
            raise MarketDataProviderError("Stooq API returned an empty response.")
        if text.startswith("<"):
            # stooq.com serves an HTML browser-verification page to some
            # clients instead of CSV; report that instead of "no data rows".
            raise MarketDataProviderError(
                "Stooq API returned HTML instead of CSV "
                "(browser verification or error page)."
            )
        try:
            reader = csv.DictReader(io.StringIO(text))
        except csv.Error as exc:
            raise MarketDataProviderError("Stooq API returned invalid CSV.") from exc

        header = [name.strip().lower() for name in (reader.fieldnames or [])]
        if not header or "date" not in header:
            # Stooq sometimes returns an HTML error page.
            raise MarketDataProviderError("Stooq API returned no data rows.")

        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        records: list[CandleRecord] = []
        for index, row in enumerate(reader):
            if not row:
                continue
            # Normalise keys.
            normalised = {str(key).strip().lower(): (value or "").strip() for key, value in row.items() if key is not None}
            raw_date = normalised.get("date")
            if not raw_date:
                continue
            try:
                bar_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
                timestamp = datetime(bar_date.year, bar_date.month, bar_date.day, tzinfo=dt_timezone.utc)
                open_price = Decimal(normalised["open"])
                high = Decimal(normalised["high"])
                low = Decimal(normalised["low"])
                close = Decimal(normalised["close"])
                volume_raw = normalised.get("volume") or "0"
                volume = Decimal(volume_raw) if volume_raw not in ("", "-") else Decimal("0")
            except (InvalidOperation, KeyError, ValueError) as exc:
                raise MarketDataProviderError(f"Stooq CSV row {index} is malformed.") from exc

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
        return records


# Aliases for callers that use a different name.
StooqAdapter = StooqDailyAdapter
EquitiesAdapter = StooqDailyAdapter
EquitiesProviderAdapter = StooqDailyAdapter
StooqEquitiesAdapter = StooqDailyAdapter
