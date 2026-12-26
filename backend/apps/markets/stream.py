"""Server-sent events for live market prices.

The cache is fed by the Alpaca trade stream and closed Binance candles. Each
SSE snapshot contains all requested symbols, so one connection fans out live
prices to the frontend without polling.
"""

import time

from apps.sse import snapshot_events

from .realtime_alpaca import get_cached_prices

MARKET_PRICES_TOPIC = "market:prices"


def normalise_symbols(symbols) -> list[str]:
    cleaned = []
    for raw in symbols or []:
        symbol = str(raw or "").strip().upper()
        if symbol and symbol not in cleaned:
            cleaned.append(symbol)
    return cleaned


def price_snapshot(symbols) -> dict:
    prices = get_cached_prices(symbols)
    return {
        "prices": [
            {
                "symbol": symbol,
                "price": format(prices[symbol], "f")
                if prices.get(symbol) is not None
                else None,
            }
            for symbol in symbols
        ]
    }


def market_price_events(
    symbols,
    *,
    max_events: int = 0,
    poll_interval: float = 3.0,
    heartbeat_every: float = 15.0,
    sleep=time.sleep,
    clock=time.monotonic,
):
    """Yield SSE text chunks with live prices for ``symbols``."""
    symbols = normalise_symbols(symbols)
    return snapshot_events(
        MARKET_PRICES_TOPIC,
        lambda: price_snapshot(symbols),
        max_events=max_events,
        poll_interval=poll_interval,
        heartbeat_every=heartbeat_every,
        sleep=sleep,
        clock=clock,
    )
