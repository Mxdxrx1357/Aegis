"""Celery tasks for market data sync, repair and provider cross-checks."""

import logging
from collections.abc import Iterable
from datetime import datetime, timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.markets.adapters import (
    BinanceSpotAdapter,
    KrakenSpotAdapter,
    MarketDataProviderError,
    StooqDailyAdapter,
)
from apps.markets.ingestion import MarketDataAdapter, floor_to_timeframe, ingest_from_adapter
from apps.markets.models import Candle, Instrument
from apps.markets.quality import (
    cross_check_provider,
    monitor_market_quality,
)
from apps.workspaces.jobs import scheduled_job

logger = logging.getLogger(__name__)


def sync_tracked_binance_candles(
    *,
    adapter: MarketDataAdapter,
    now: datetime,
    timeframes: Iterable[str] | None = None,
    lookback: timedelta | None = None,
    fallback_adapter: MarketDataAdapter | None = None,
) -> dict:
    """Fetch recent candles for every tracked Binance instrument.

    When the primary provider fails and ``fallback_adapter`` is set, the same
    window is requested from the fallback provider.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if timeframes is None:
        timeframes = settings.MARKET_DATA_SYNC_TIMEFRAMES
    if lookback is None:
        lookback = settings.MARKET_DATA_SYNC_LOOKBACK
    timeframes = list(timeframes)

    summary = {
        "inserted": 0,
        "updated": 0,
        "rejected": 0,
        "failed": [],
        "fallback_used": 0,
    }
    instruments = Instrument.objects.filter(is_active=True, exchange__iexact="BINANCE")
    for instrument in instruments:
        for timeframe in timeframes:
            start = floor_to_timeframe(now - lookback, timeframe)
            end = floor_to_timeframe(now, timeframe)
            result = None
            error = None
            try:
                result = ingest_from_adapter(
                    adapter=adapter,
                    instrument=instrument,
                    timeframe=timeframe,
                    start=start,
                    end=end,
                )
            except MarketDataProviderError as exc:
                error = exc
                if fallback_adapter is not None:
                    try:
                        result = ingest_from_adapter(
                            adapter=fallback_adapter,
                            instrument=instrument,
                            timeframe=timeframe,
                            start=start,
                            end=end,
                        )
                        summary["fallback_used"] += 1
                        logger.warning(
                            "Primary provider failed for %s %s; used fallback: %s",
                            instrument,
                            timeframe,
                            exc,
                        )
                        error = None
                    except (MarketDataProviderError, ValueError) as fallback_exc:
                        error = MarketDataProviderError(
                            f"{exc}; fallback failed: {fallback_exc}"
                        )
            if error is not None:
                logger.warning(
                    "Market data sync failed for %s %s: %s", instrument, timeframe, error
                )
                summary["failed"].append(
                    {
                        "instrument": str(instrument),
                        "timeframe": timeframe,
                        "error": str(error),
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


def sync_tracked_equities_candles(
    *,
    adapter: MarketDataAdapter,
    now: datetime,
    timeframes: Iterable[str] | None = None,
    lookback: timedelta | None = None,
) -> dict:
    """Fetch recent candles for every tracked equities instrument."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if timeframes is None:
        timeframes = settings.MARKET_DATA_SYNC_TIMEFRAMES
    if lookback is None:
        lookback = settings.MARKET_DATA_SYNC_LOOKBACK
    timeframes = [tf for tf in list(timeframes) if tf in {"1d", "1w", "1mo"}]

    summary = {
        "inserted": 0,
        "updated": 0,
        "rejected": 0,
        "failed": [],
    }
    instruments = Instrument.objects.filter(
        is_active=True,
        market__in=[Instrument.Market.EQUITY, Instrument.Market.ETF, Instrument.Market.INDEX],
    )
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
            except (MarketDataProviderError, ValueError) as exc:
                logger.warning(
                    "Equities market data sync failed for %s %s: %s", instrument, timeframe, exc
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
    return summary


@shared_task(ignore_result=True)
@scheduled_job
def sync_equities_candles() -> dict:
    """Scheduled task: sync recent equities candles from Stooq."""
    summary = sync_tracked_equities_candles(
        adapter=StooqDailyAdapter(),
        now=timezone.now(),
    )
    logger.info(
        "Equities candle sync finished: %d inserted, %d updated, %d rejected, %d failed",
        summary["inserted"],
        summary["updated"],
        summary["rejected"],
        len(summary["failed"]),
    )
    return summary


@shared_task(ignore_result=True)
@scheduled_job
def sync_binance_candles() -> dict:
    """Scheduled task: sync recent Binance candles with a fallback provider."""
    fallback = (
        KrakenSpotAdapter()
        if getattr(settings, "MARKET_DATA_FALLBACK_ENABLED", True)
        else None
    )
    summary = sync_tracked_binance_candles(
        adapter=BinanceSpotAdapter(),
        fallback_adapter=fallback,
        now=timezone.now(),
    )
    logger.info(
        "Binance candle sync finished: %d inserted, %d updated, %d rejected, %d failed",
        summary["inserted"],
        summary["updated"],
        summary["rejected"],
        len(summary["failed"]),
    )
    return summary


@shared_task(ignore_result=True)
@scheduled_job
def monitor_and_repair_market_data() -> dict:
    """Scheduled task: check quality, repair gaps and update incident history."""
    now = timezone.now()
    adapter = BinanceSpotAdapter() if getattr(settings, "MARKET_DATA_REPAIR_ENABLED", True) else None
    checked = monitor_market_quality(now=now, adapter=adapter, repair=adapter is not None)
    return {"checked": checked}


@shared_task(ignore_result=True)
@scheduled_job
def cross_check_market_data() -> dict:
    """Scheduled task: compare stored candles with the second provider."""
    if not getattr(settings, "MARKET_DATA_CROSS_CHECK_ENABLED", True):
        return {"checked": 0, "mismatches": 0}
    now = timezone.now()
    lookback = getattr(settings, "MARKET_DATA_CROSS_CHECK_LOOKBACK", timedelta(days=2))
    adapter = KrakenSpotAdapter()
    checked = 0
    mismatches = 0
    instruments = Instrument.objects.filter(
        is_active=True, exchange__iexact="BINANCE", market=Instrument.Market.CRYPTO
    )
    for instrument in instruments:
        timeframes = list(
            Candle.objects.filter(instrument=instrument)
            .values_list("timeframe", flat=True)
            .distinct()
        )
        for timeframe in timeframes:
            if timeframe not in ("1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"):
                continue
            try:
                mismatches += cross_check_provider(
                    instrument,
                    timeframe,
                    adapter,
                    now=now,
                    lookback=lookback,
                    tolerance=getattr(settings, "MARKET_DATA_CROSS_CHECK_TOLERANCE", 0.02),
                )
                checked += 1
            except Exception:  # noqa: BLE001 - one provider error must not stop checks.
                logger.exception(
                    "Market data cross-check failed for %s %s", instrument, timeframe
                )
    return {"checked": checked, "mismatches": mismatches}


def prune_old_candles() -> int:
    """Delete candles older than the retention window."""
    from django.conf import settings
    from django.utils import timezone

    raw = getattr(settings, "CANDLE_RETENTION_DAYS", 0)
    try:
        days = int(raw)
    except (TypeError, ValueError):
        days = 0
    if days <= 0:
        return 0
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = Candle.objects.filter(timestamp__lt=cutoff).delete()
    logger.info("Pruned %d old candles.", deleted)
    return deleted
