"""Real-time Binance kline stream helpers.

Closed candles are stored through the normal idempotent ingestion path, so the
existing ``candles_ingested`` signal queues automatic paper links immediately
(ADR 0027). The websocket connection is injectable for tests.
"""

import asyncio
import contextlib
import inspect
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.markets.adapters.binance import INTERVALS
from apps.markets.ingestion import (
    _FIXED_TIMEFRAME_SECONDS,
    CandleRecord,
    ingest_candles,
)
from apps.markets.models import Candle, Instrument

logger = logging.getLogger(__name__)

_EPOCH = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)
_TIMEFRAME_BY_INTERVAL = {interval: timeframe for timeframe, interval in INTERVALS.items()}
_BAR_SECONDS = {
    **_FIXED_TIMEFRAME_SECONDS,
    Candle.Timeframe.W1: 604800,
    Candle.Timeframe.MN1: 2592000,
}
# A closed bar that arrives more than this many bar lengths after its start is
# reported as delayed (one bar of normal close/latency is expected).
DELAYED_EVENT_BAR_FACTOR = 2

# Process-local counters since the stream worker started. They are included in
# the stream heartbeat so a delayed, duplicated or out-of-order event is
# visible without grepping logs.
_stream_event_counts = {
    "late_events": 0,
    "duplicate_events": 0,
    "delayed_events": 0,
}


def stream_event_counts() -> dict[str, int]:
    """Return a copy of the stream event anomaly counters."""
    return dict(_stream_event_counts)


def reset_stream_event_counts() -> None:
    """Reset the stream event anomaly counters (used by tests)."""
    for key in _stream_event_counts:
        _stream_event_counts[key] = 0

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
    """Build the Binance combined-stream URL for ``(symbol, timeframe)`` pairs."""
    names = list(dict.fromkeys(kline_stream_name(symbol, timeframe) for symbol, timeframe in streams))
    if not names:
        raise ValueError("At least one stream is required.")
    return f"{base_url.rstrip('/')}/stream?streams={'/'.join(names)}"


# Binance answers HTTP 451 from regions it does not serve. Public market data
# streams are still available from this market-data-only host.
REGION_BLOCKED_STREAM_HINT = (
    "Binance stream refused HTTP 451: Binance is not available from this "
    "server's location. For public market data, set BINANCE_KLINE_STREAM_URL="
    "wss://data-stream.binance.vision."
)


def websocket_http_status(exc: BaseException) -> int | None:
    """Return the HTTP status that refused a websocket handshake, if any.

    ``websockets`` raises ``InvalidStatus`` with ``response.status_code`` on
    current releases and ``InvalidStatusCode`` with ``status_code`` on older
    ones. Other connection errors carry no HTTP status.
    """
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def is_region_blocked_error(exc: BaseException) -> bool:
    """True when the websocket host refused the connection with HTTP 451."""
    return websocket_http_status(exc) == 451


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
    timeframe = _TIMEFRAME_BY_INTERVAL.get(str(kline.get("i") or ""))
    if timeframe is None:
        return None
    symbol = str(data.get("s") or kline.get("s") or "").strip().upper()
    if not symbol:
        return None
    try:
        record = CandleRecord(
            timestamp=_ms_to_datetime(int(kline["t"])),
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


def ingest_kline_event(event: KlineEvent, *, now: datetime | None = None) -> int:
    """Store one closed real-time candle. Return the number of inserted rows.

    While the row is still stored idempotently, the event is classified for
    monitoring: a bar older than the newest stored bar is out-of-order, an
    identical redelivery is a duplicate, and a bar arriving more than
    ``DELAYED_EVENT_BAR_FACTOR`` bar lengths after its start is delayed.
    Counts are exposed through ``stream_event_counts()`` and the stream
    heartbeat.
    """
    if not event.closed:
        return 0
    instrument = Instrument.objects.filter(
        exchange__iexact="BINANCE",
        symbol__iexact=event.symbol,
        is_active=True,
    ).first()
    if instrument is None:
        return 0
    latest = (
        Candle.objects.filter(instrument=instrument, timeframe=event.timeframe)
        .order_by("-timestamp")
        .values_list("timestamp", flat=True)
        .first()
    )
    result = ingest_candles(
        instrument=instrument,
        timeframe=event.timeframe,
        records=[event.record],
        source="binance:stream",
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

    bar_timestamp = event.record.timestamp.astimezone(dt_timezone.utc)
    if latest is not None and bar_timestamp < latest.astimezone(dt_timezone.utc):
        _stream_event_counts["late_events"] += 1
        logger.warning(
            "Out-of-order real-time candle for %s %s: bar %s is older than the newest stored bar %s.",
            event.symbol,
            event.timeframe,
            bar_timestamp.isoformat(),
            latest.astimezone(dt_timezone.utc).isoformat(),
        )
    if result.inserted == 0 and result.updated > 0 and result.revised == 0:
        _stream_event_counts["duplicate_events"] += 1
        logger.debug(
            "Duplicate real-time candle for %s %s at %s.",
            event.symbol,
            event.timeframe,
            bar_timestamp.isoformat(),
        )
    bar_seconds = _BAR_SECONDS.get(event.timeframe)
    if bar_seconds:
        current = (now or timezone.now()).astimezone(dt_timezone.utc)
        if (current - bar_timestamp).total_seconds() > bar_seconds * DELAYED_EVENT_BAR_FACTOR:
            _stream_event_counts["delayed_events"] += 1
            logger.debug(
                "Delayed real-time candle for %s %s: bar %s arrived %s seconds after its start.",
                event.symbol,
                event.timeframe,
                bar_timestamp.isoformat(),
                int((current - bar_timestamp).total_seconds()),
            )
    try:
        from .realtime_alpaca import update_price

        update_price(instrument.symbol, event.record.close)
    except Exception:  # noqa: BLE001 - price cache is best effort.
        pass
    return result.inserted


def default_connect(url: str, **kwargs):
    """Return an async websocket context manager using the websockets package."""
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


async def _discover_streams(discover_streams) -> list[tuple[str, str]]:
    streams = discover_streams()
    if inspect.isawaitable(streams):
        streams = await streams
    return sorted(set(streams or []))


async def _stream_connection(
    *,
    streams: list[tuple[str, str]],
    url: str,
    on_message: MessageHandler,
    connect: Connector | None,
    discover_streams,
    refresh_seconds: float,
    discovery_seconds: float,
) -> None:
    """Run one websocket connection until refresh time, failure or list change."""
    connection_task = asyncio.create_task(
        consume_kline_stream(url, on_message, connect=connect)
    )
    try:
        started = time.monotonic()
        while True:
            remaining = refresh_seconds - (time.monotonic() - started)
            if remaining <= 0:
                logger.info("Refreshing real-time stream subscriptions.")
                return
            done, _ = await asyncio.wait(
                {connection_task}, timeout=min(discovery_seconds, remaining)
            )
            if connection_task in done:
                connection_task.result()
                raise ConnectionError("The real-time stream connection closed.")
            try:
                latest = await _discover_streams(discover_streams)
            except Exception:  # noqa: BLE001 - keep the current stream after a transient error.
                logger.exception("Could not check real-time streams.")
                continue
            if latest != streams:
                logger.info("Active real-time stream list changed; reconnecting.")
                return
    finally:
        if not connection_task.done():
            connection_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await connection_task


async def run_stream_supervisor(
    *,
    discover_streams: Callable[[], object | Awaitable[object]],
    on_message: MessageHandler,
    base_url: str,
    refresh_seconds: float = 60.0,
    discovery_seconds: float = 2.0,
    reconnect_seconds: float = 5.0,
    connect: Connector | None = None,
    max_connections: int | None = None,
    on_heartbeat: Callable[[dict], object | Awaitable[object]] | None = None,
    heartbeat_seconds: float = 30.0,
) -> int:
    """Keep a websocket connection in sync with the active stream list.

    The connection is replaced when the stream list from ``discover_streams``
    changes, when ``refresh_seconds`` passes, or after an error. ``max_connections``
    exists only for tests; production leaves it as None.

    ``on_heartbeat`` is called at most every ``heartbeat_seconds`` with a small
    detail dict (stream count, connection attempts, last error). It lets the
    worker record a service heartbeat even when no links are active or the
    provider is unreachable, because it reports that this process is running.
    A failing callback is logged and never stops the stream.
    """
    if refresh_seconds <= 0:
        raise ValueError("refresh_seconds must be greater than zero.")
    if discovery_seconds <= 0:
        raise ValueError("discovery_seconds must be greater than zero.")
    if reconnect_seconds < 0:
        raise ValueError("reconnect_seconds must not be negative.")
    if heartbeat_seconds <= 0:
        raise ValueError("heartbeat_seconds must be greater than zero.")
    connections = 0
    stream_count = 0
    last_error = ""
    last_heartbeat: float | None = None

    async def send_heartbeat() -> None:
        nonlocal last_heartbeat
        if on_heartbeat is None:
            return
        now = time.monotonic()
        if last_heartbeat is not None and now - last_heartbeat < heartbeat_seconds:
            return
        last_heartbeat = now
        try:
            result = on_heartbeat(
                {
                    "streams": stream_count,
                    "connection_attempts": connections,
                    "last_error": last_error,
                    **stream_event_counts(),
                }
            )
            if inspect.isawaitable(result):
                await result
        except Exception:  # noqa: BLE001 - a failed heartbeat must not stop the stream.
            logger.exception("Could not record the real-time stream heartbeat.")

    while max_connections is None or connections < max_connections:
        try:
            streams = await _discover_streams(discover_streams)
        except Exception:  # noqa: BLE001 - retry discovery after a transient database error.
            last_error = "stream discovery failed"
            logger.exception("Could not discover real-time streams.")
            await send_heartbeat()
            await asyncio.sleep(reconnect_seconds or discovery_seconds)
            continue
        stream_count = len(streams)
        await send_heartbeat()
        if not streams:
            logger.debug("No active paper strategy links need a real-time stream.")
            await asyncio.sleep(discovery_seconds)
            continue
        url = build_combined_stream_url(streams, base_url=base_url)
        connections += 1
        try:
            await _stream_connection(
                streams=streams,
                url=url,
                on_message=on_message,
                connect=connect,
                discover_streams=discover_streams,
                refresh_seconds=refresh_seconds,
                discovery_seconds=discovery_seconds,
            )
            last_error = ""
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect on network or provider errors.
            if is_region_blocked_error(exc):
                last_error = REGION_BLOCKED_STREAM_HINT
                logger.warning(REGION_BLOCKED_STREAM_HINT)
            else:
                last_error = str(exc)[:200]
                logger.warning("Real-time stream connection failed: %s", exc)
            await send_heartbeat()
            await asyncio.sleep(reconnect_seconds)
    return connections
