"""Real-time paper trading stream wiring.

The market stream layer parses websocket messages and stores closed candles.
This module finds the Binance streams needed by active paper strategy links
and runs the async message handler without blocking the event loop.
"""

from asgiref.sync import sync_to_async
from django.utils import timezone

from apps.markets.adapters.binance import INTERVALS
from apps.markets.realtime import ingest_kline_event, parse_kline_message
from apps.workspaces.models import ServiceHeartbeat
from apps.workspaces.services import record_service_heartbeat

from .models import PaperStrategyLink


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
    if event is None:
        return 0
    return await sync_to_async(ingest_kline_event)(event)


def record_paper_stream_heartbeat(detail: dict | None = None) -> None:
    """Record that the real-time paper stream worker is running.

    Service health reports ``realtime_stream`` as ``ok`` while this heartbeat
    is fresh. It reports that the worker process is alive, not that the market
    data provider is reachable; ``detail`` carries the current stream count,
    connection attempts and last error for diagnosis.
    """
    payload = {"recorded_at": timezone.now().isoformat()}
    payload.update(detail or {})
    record_service_heartbeat(ServiceHeartbeat.Service.REALTIME_STREAM, payload)


async def record_paper_stream_heartbeat_async(detail: dict | None = None) -> None:
    """Async wrapper used by the stream supervisor."""
    await sync_to_async(record_paper_stream_heartbeat)(detail)
