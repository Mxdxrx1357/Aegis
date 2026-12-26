"""Real-time Alpaca market data stream for live prices.

Trade messages update an in-memory price cache. The Alpaca broker adapter reads
this cache first and falls back to the REST endpoint when a price is missing.
"""

import asyncio
import contextlib
import json
import logging
import threading
import time
from decimal import Decimal, InvalidOperation
from typing import Callable

logger = logging.getLogger(__name__)

DEFAULT_STREAM_URL = "wss://stream.data.alpaca.markets/v2/iex"

_PRICE_CACHE: dict[str, Decimal] = {}
_CACHE_LOCK = threading.Lock()


def get_cached_price(symbol: str) -> Decimal | None:
    symbol = (symbol or "").strip().upper()
    with _CACHE_LOCK:
        return _PRICE_CACHE.get(symbol)


def update_price(symbol: str, price) -> None:
    try:
        value = Decimal(str(price))
    except (InvalidOperation, ValueError, TypeError):
        return
    symbol = (symbol or "").strip().upper()
    if not symbol:
        return
    with _CACHE_LOCK:
        _PRICE_CACHE[symbol] = value
    try:
        from apps.events import notify

        notify("market:prices")
    except Exception:  # noqa: BLE001 - notifications are best effort.
        pass


def get_cached_prices(symbols) -> dict[str, Decimal | None]:
    return {
        (symbol or "").strip().upper(): get_cached_price(symbol)
        for symbol in symbols
    }


def clear_cache() -> None:
    with _CACHE_LOCK:
        _PRICE_CACHE.clear()


def parse_trade_message(raw) -> list[tuple[str, Decimal]]:
    """Parse an Alpaca trade message into (symbol, price) pairs."""
    try:
        payload = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        payload = [payload]
    result: list[tuple[str, Decimal]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        if item.get("T") != "t" and item.get("type") != "trade":
            # Alpaca trade updates use "T": "t".
            if "T" in item and item.get("T") != "t":
                continue
        symbol = item.get("S") or item.get("symbol")
        price = item.get("p") or item.get("price")
        if symbol is None or price is None:
            continue
        try:
            result.append((str(symbol).upper(), Decimal(str(price))))
        except (InvalidOperation, ValueError):
            continue
    return result


async def _authenticate(connection, api_key: str, api_secret: str) -> None:
    await connection.send(
        json.dumps({"action": "auth", "key": api_key, "secret": api_secret})
    )
    raw = await connection.recv()
    try:
        messages = json.loads(raw)
    except (TypeError, ValueError):
        messages = [raw]
    if not isinstance(messages, list):
        messages = [messages]
    for msg in messages:
        if isinstance(msg, dict) and msg.get("T") == "error":
            raise ValueError(msg.get("msg", "Alpaca auth failed"))


async def _subscribe(connection, symbols: list[str]) -> None:
    await connection.send(json.dumps({"action": "subscribe", "trades": symbols}))


async def run_alpaca_price_stream(
    *,
    api_key: str,
    api_secret: str,
    symbols: list[str],
    base_url: str = DEFAULT_STREAM_URL,
    reconnect_seconds: float = 5.0,
    max_connections: int | None = None,
    connect=None,
    stop_event=None,
) -> int:
    """Run the Alpaca price stream, updating the cache. Returns connection count."""
    symbols = [s.strip().upper() for s in (symbols or []) if s and s.strip()]
    if not symbols:
        return 0
    connections = 0
    while not (stop_event is not None and stop_event.is_set()) and (
        max_connections is None or connections < max_connections
    ):
        try:
            connector = connect
            if connector is None:
                from websockets.asyncio.client import connect as _connect

                connector = _connect
            async with connector(base_url) as connection:
                await _authenticate(connection, api_key, api_secret)
                await _subscribe(connection, symbols)
                connections += 1

                while True:
                    raw = await connection.recv()
                    for symbol, price in parse_trade_message(raw):
                        update_price(symbol, price)
        except Exception:  # noqa: BLE001
            logger.exception("Alpaca price stream connection failed.")
        # Sleep in small steps so a stop event is honoured quickly.
        waited = 0.0
        step = 0.1
        while waited < reconnect_seconds and not (
            stop_event is not None and stop_event.is_set()
        ):
            await asyncio.sleep(min(step, reconnect_seconds - waited))
            waited += step
    return connections


def start_alpaca_price_stream_thread(
    *,
    api_key: str,
    api_secret: str,
    symbols: list[str],
    base_url: str = DEFAULT_STREAM_URL,
    stop_event=None,
) -> tuple[threading.Thread, object]:
    """Start the stream in a daemon thread and return it."""

    if stop_event is None:
        stop_event = threading.Event()

    def runner():
        try:
            asyncio.run(
                run_alpaca_price_stream(
                    api_key=api_key,
                    api_secret=api_secret,
                    symbols=symbols,
                    base_url=base_url,
                    stop_event=stop_event,
                )
            )
        except Exception:  # noqa: BLE001
            logger.exception("Alpaca price stream thread crashed.")

    thread = threading.Thread(target=runner, daemon=True, name="alpaca-price-stream")
    thread.start()
    return thread, stop_event
