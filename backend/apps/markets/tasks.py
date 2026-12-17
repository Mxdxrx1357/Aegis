"""Celery tasks for scheduled market data ingestion.

``sync_binance_candles`` runs from Celery Beat (see ``CELERY_BEAT_SCHEDULE``).
For each tracked Binance instrument it refetches a short recent window for each
configured timeframe and upserts the bars. A failed request for one instrument
is logged and recorded; it does not stop the other instruments.
"""

import logging
from collections.abc import Iterable
from datetime import datetime, timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.markets.adapters import BinanceSpotAdapter, MarketDataProviderError
from apps.markets.ingestion import MarketDataAdapter, floor_to_timeframe, ingest_from_adapter
from apps.markets.models import Instrument

logger = logging.getLogger(__name__)


def sync_tracked_binance_candles(
    *,
    adapter: MarketDataAdapter,
    now: datetime,
    timeframes: Iterable[str] | None = None,
    lookback: timedelta | None = None,
) -> dict:
    """Fetch recent candles for every tracked Binance instrument.

    For each timeframe the window runs from ``floor(now - lookback)`` to
    ``floor(now)`` on the timeframe grid. Returns a summary with the counts of
    inserted, updated and rejected candles and a ``failed`` list.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if timeframes is None:
        timeframes = settings.MARKET_DATA_SYNC_TIMEFRAMES
    if lookback is None:
        lookback = settings.MARKET_DATA_SYNC_LOOKBACK
    timeframes = list(timeframes)

    summary = {"inserted": 0, "updated": 0, "rejected": 0, "failed": []}
    instruments = Instrument.objects.filter(is_active=True, exchange__iexact="BINANCE")
    for instrument in instruments:
        for timeframe in timeframes:
            start = floor_to_timeframe(now - lookback, timeframe)
            end = floor_to_timeframe(now, timeframe)
            try:
                result = ingest_from_adapter(
                    adapter=adapter,
                    instrument=instrument,
                    timeframe=timeframe,
                    start=start,
                    end=end,
                )
            except MarketDataProviderError as exc:
                logger.warning(
                    "Market data sync failed for %s %s: %s", instrument, timeframe, exc
                )
                summary["failed"].append(
                    {
                        "instrument": str(instrument),
                        "timeframe": timeframe,
                        "error": str(exc),
                    }
                )
                continue
            summary["inserted"] += result.inserted
            summary["updated"] += result.updated
            summary["rejected"] += len(result.rejected)
            if result.rejected:
                logger.warning(
                    "Market data sync rejected %d rows for %s %s",
                    len(result.rejected),
                    instrument,
                    timeframe,
                )
    return summary


@shared_task(ignore_result=True)
def sync_binance_candles() -> dict:
    """Scheduled task: sync recent Binance candles for tracked instruments."""
    summary = sync_tracked_binance_candles(adapter=BinanceSpotAdapter(), now=timezone.now())
    logger.info(
        "Binance candle sync finished: %d inserted, %d updated, %d rejected, %d failed",
        summary["inserted"],
        summary["updated"],
        summary["rejected"],
        len(summary["failed"]),
    )
    return summary
