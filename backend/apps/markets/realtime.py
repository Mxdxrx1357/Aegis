"""Real-time Binance kline stream helpers.

The stream gives closed candles as soon as each bar ends, so automatic paper
strategy links can run without waiting for the scheduled REST sync (ADR 0027).
Messages are parsed into ``CandleRecord`` rows and stored through the normal
idempotent ingestion path, so the existing ``candles_ingested`` signal queues
the paper trading task exactly like REST ingestion does.

The websocket connection is injectable for tests. No test opens a network
connection; tests pass a fake async connection.
"""

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from apps.markets.adapters.binance import INTERVALS
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.models import Instrument

logger = logging.getLogger(__name__)

_EPOCH = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)
_TIMEFRAME_BY_INTERVAL = {interval: timeframe for timeframe, interval in INTERVALS.items()}

MessageHandler = Callable[[object], object | Awaitable[object]]
Connector = Callable[..., object]


@dataclass(frozen=True)
class KlineEvent:
    """One parsed Binance kline event."""

    symbol: str
    timeframe: str
    record: CandleRecord
    closed: bool


def kline_stream_name(symbol: str, timeframe: str) -> str:
    """Return the Binance combined-stream name, e.g. ``btcusdt@kline_1m``."""
    if timeframe not in INTERVALS:
        raise ValueError(f"Unknown timeframe: {timeframe!r}")
    symbol = (symbol or "").strip().lower()
    if not symbol:
        raise ValueError("Instrument symbol is empty.")
    return f"{symbol}@kline_{INTERVALS[timeframe]}"


def build_combined_stream_url(
    streams: Iterable[tuple[str, str]],
    *,
    base_url: str,
) -> str:
    """Build the Binance combined-stream websocket URL for ``(symbol, timeframe)`` pairs."""
    names = []
    seen = set()
    for symbol, timeframe in streams:
        name = kline_stream_name(symbol, timeframe)
        if name not in seen:
            seen.add(name)
            names.append(name)
    if not names:
        raise ValueError("At least one stream is required.")
    return f"{base_url.rstrip('/')}/stream?streams={'/'.join(names)}"


def _ms_to_datetime(milliseconds: int) -> datetime:
    return _EPOCH + timedelta(milliseconds=milliseconds)


def parse_kline_message(raw: object) -> KlineEvent | None:
    """Parse a Binance websocket message. Return None for non-kline or bad input."""
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(raw, str):
        try:
            payload = json.loads(raw)
        except (ValueError, TypeError):
            return None
    else:
        payload = raw
    if not isinstance(payload, dict):
        return None
    data = payload.get("data", payload)
    if not isinstance(data, dict) or data.get("e") != "kline":
        return None
    kline = data.get("k")
    if not isinstance(kline, dict):
        return None
    interval = str(kline.get("i") or "")
    timeframe = _TIMEFRAME_BY_INTERVAL.get(interval)
    if timeframe is None:
        return None
    symbol = str(data.get("s") or kline.get("s") or "").strip().upper()
    if not symbol:
        return None
    try:
        open_ms = int(kline["t"])
        record = CandleRecord(
            timestamp=_ms_to_datetime(open_ms),
            open=Decimal(str(kline["o"])),
            high=Decimal(str(kline["h"])),
            low=Decimal(str(kline["l"])),
            close=Decimal(str(kline["c"])),
            volume=Decimal(str(kline.get("v", "0"))),
        )
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None
    return KlineEvent(
        symbol=symbol,
        timeframe=timeframe,
        record=record,
        closed=kline.get("x") is True,
    )


def ingest_kline_event(event: KlineEvent) -> int:
    """Store one closed real-time candle. Return the number of inserted rows."""
    if not event.closed:
        return 0
    instrument = Instrument.objects.filter(
        exchange__iexact="BINANCE",
        symbol__iexact=event.symbol,
        is_active=True,
    ).first()
    if instrument is None:
        return 0
    result = ingest_candles(
        instrument=instrument,
        timeframe=event.timeframe,
        records=[event.record],
    )
    if result.rejected:
        logger.warning(
            "Rejected real-time candle for %s %s at %s: %s",
            event.symbol,
            event.timeframe,
            event.record.timestamp,
            result.rejected[0].reason,
        )
        return 0
    return result.inserted


def default_connect(url: str, **kwargs):
    """Create an asyncio websocket connection using the websockets package."""
    from websockets.asyncio.client import connect

    return connect(url, **kwargs)


async def consume_kline_stream(
    url: str,
    on_message: MessageHandler,
    *,
    connect: Connector | None = None,
    **connect_options,
) -> None:
    """Read messages from one websocket URL until the connection closes."""
    connector = connect or default_connect
    async with connector(url, **connect_options) as connection:
        while True:
            raw = await connection.recv()
            try:
                result = on_message(raw)
                if inspect.isawaitable(result):
                    await result
            except Exception:  # noqa: BLE001 - one bad message must not close the stream.
                logger.exception("Could not process a real-time kline message.")


async def run_stream_supervisor(
    *,
    discover_streams: Callable[[], object | Awaitable[object]],
    on_message: MessageHandler,
    base_url: str,
    refresh_seconds: float = 60.0,
    reconnect_seconds: float = 5.0,
    connect: Connector | None = None,
    max_connections: int | None = None,
) -> int:
    """Keep a websocket connection open and refresh the stream list.

    Each connection runs for ``refresh_seconds``. After that it closes and
    reconnects with a fresh ``discover_streams()`` result, so new or removed
    paper strategy links take effect without restarting the worker.
    ``max_connections`` exists only for tests; production leaves it as None.
    """
    if refresh_seconds <= 0:
        raise ValueError("refresh_seconds must be greater than zero.")
    if reconnect_seconds < 0:
        raise ValueError("reconnect_seconds must not be negative.")
    connections = 0
    while max_connections is None or connections < max_connections:
        try:
            streams = discover_streams()
            if inspect.isawaitable(streams):
                streams = await streams
        except Exception:  # noqa: BLE001 - retry discovery after a transient database error.
            logger.exception("Could not discover real-time streams.")
            await asyncio.sleep(reconnect_seconds)
            continue
        stream_pairs = list(streams or [])
        if not stream_pairs:
            logger.info("No active paper strategy links need a real-time stream.")
            await asyncio.sleep(max(reconnect_seconds, 1.0))
            continue
        url = build_combined_stream_url(stream_pairs, base_url=base_url)
        connections += 1
        try:
            await asyncio.wait_for(
                consume_kline_stream(url, on_message, connect=connect),
                timeout=refresh_seconds,
            )
        except asyncio.TimeoutError:
            logger.info("Refreshing real-time stream subscriptions.")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect on network or provider errors.
            logger.warning("Real-time stream connection failed: %s", exc)
            await asyncio.sleep(reconnect_seconds)
    return connections
