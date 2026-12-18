"""Real-time paper trading stream wiring.

The market stream layer parses websocket messages and stores closed candles.
This module finds the Binance streams needed by active paper strategy links
and runs the async message handler without blocking the event loop.
"""

import logging

from asgiref.sync import sync_to_async

from apps.markets.adapters.binance import INTERVALS
from apps.markets.models import Instrument
from apps.markets.realtime import ingest_kline_event, parse_kline_message

from .models import PaperStrategyLink

logger = logging.getLogger(__name__)


def discover_paper_kline_streams() -> list[tuple[str, str]]:
    """Return sorted ``(symbol, timeframe)`` pairs for active paper links."""
    rows = (
        PaperStrategyLink.objects.filter(
            is_active=True,
            account__is_active=True,
            account__workspace__is_active=True,
            instrument__is_active=True,
            instrument__exchange__iexact="BINANCE",
        )
        .values_list("instrument__symbol", "timeframe")
        .distinct()
    )
    return sorted(
        {
            (str(symbol).upper(), timeframe)
            for symbol, timeframe in rows
            if timeframe in INTERVALS
        }
    )


async def discover_paper_kline_streams_async() -> list[tuple[str, str]]:
    """Async wrapper used by the stream supervisor."""
    return await sync_to_async(discover_paper_kline_streams)()


async def handle_paper_kline_message(raw: object) -> int:
    """Process one websocket message; closed candles reach normal ingestion."""
    event = parse_kline_message(raw)
    if event is None or not event.closed:
        return 0
    return await sync_to_async(ingest_kline_event)(event)
