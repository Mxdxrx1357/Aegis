"""Read queries for market data.

Views call these functions instead of building querysets themselves.
"""

from datetime import datetime

from .models import Candle, Instrument

DEFAULT_CANDLE_LIMIT = 500
MAX_CANDLE_LIMIT = 1000


def list_instruments(
    *,
    market: str | None = None,
    exchange: str | None = None,
    search: str | None = None,
    active_only: bool = False,
):
    """Return instruments, filtered by market, exchange and a text search."""
    queryset = Instrument.objects.all()
    if market:
        queryset = queryset.filter(market=market)
    if exchange:
        queryset = queryset.filter(exchange=exchange.strip().upper())
    if search and search.strip():
        term = search.strip()
        queryset = queryset.filter(symbol__icontains=term) | queryset.filter(
            name__icontains=term
        )
    if active_only:
        queryset = queryset.filter(is_active=True)
    return queryset.order_by("market", "symbol")


def get_candles(
    *,
    instrument: Instrument,
    timeframe: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = DEFAULT_CANDLE_LIMIT,
    latest: bool = False,
) -> list[Candle]:
    """Return candles for one instrument and timeframe, oldest first.

    ``start`` and ``end`` are inclusive bounds on the bar start time. Both must
    be timezone-aware (UTC). ``limit`` is capped at ``MAX_CANDLE_LIMIT``.
    With ``latest=True`` the newest ``limit`` candles in the window are
    returned instead of the oldest, still ordered oldest first.
    """
    limit = max(1, min(limit, MAX_CANDLE_LIMIT))
    queryset = Candle.objects.filter(instrument=instrument, timeframe=timeframe)
    if start is not None:
        queryset = queryset.filter(timestamp__gte=start)
    if end is not None:
        queryset = queryset.filter(timestamp__lte=end)
    if latest:
        rows = list(queryset.order_by("-timestamp")[:limit])
        rows.reverse()
        return rows
    return list(queryset.order_by("timestamp")[:limit])
