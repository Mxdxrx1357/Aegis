"""Celery tasks for market data sync, repair and provider cross-checks.

Which adapter serves a request comes from the provider registry in
``apps.markets.adapters.registry``: the configured primary provider first and,
for each instrument and timeframe the primary cannot serve or fails on, every
other capable provider marked as failover, in priority order.
"""

import logging
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.markets.adapters import (
    MarketDataProviderError,
    create_adapter,
    secondary_providers,
)
from apps.markets.adapters.registry import adapter_supports
from apps.markets.ingestion import MarketDataAdapter, floor_to_timeframe, ingest_from_adapter
from apps.markets.models import Candle, Instrument
from apps.markets.provider_health import check_provider_contracts
from apps.markets.quality import (
    cross_check_provider,
    monitor_market_quality,
)
from apps.workspaces.jobs import scheduled_job

logger = logging.getLogger(__name__)

EQUITIES_MARKETS = (
    Instrument.Market.EQUITY,
    Instrument.Market.ETF,
    Instrument.Market.INDEX,
)


def _candidate_adapters(
    adapter: MarketDataAdapter,
    fallbacks: Iterable[MarketDataAdapter],
    *,
    instrument: Instrument,
    timeframe: str,
) -> list[MarketDataAdapter]:
    """Adapters able to serve this instrument and timeframe, primary first.

    Registered adapters declare capabilities; a candidate that cannot serve
    the market, exchange or timeframe is skipped instead of being called.
    Adapters without declared capabilities (hand-written fakes) are always
    candidates. Duplicate providers are dropped so a primary listed as a
    fallback is not called twice.
    """
    candidates: list[MarketDataAdapter] = []
    seen: set[object] = set()
    for candidate in [adapter, *fallbacks]:
        if candidate is None:
            continue
        if not adapter_supports(
            candidate,
            market=instrument.market,
            timeframe=timeframe,
            exchange=instrument.exchange,
        ):
            continue
        name = getattr(candidate, "provider_name", None)
        key: object = (
            name.strip().lower()
            if isinstance(name, str) and name.strip()
            else id(candidate)
        )
        if key in seen:
            continue
        seen.add(key)
        candidates.append(candidate)
    return candidates


def _sync_tracked_candles(
    *,
    adapter: MarketDataAdapter,
    fallback_adapters: Sequence[MarketDataAdapter] | None,
    instruments,
    now: datetime,
    timeframes: list[str],
    lookback: timedelta,
) -> dict:
    fallbacks = [candidate for candidate in (fallback_adapters or []) if candidate is not None]
    summary = {
        "inserted": 0,
        "updated": 0,
        "rejected": 0,
        "failed": [],
        "fallback_used": 0,
    }
    for instrument in instruments:
        for timeframe in timeframes:
            start = floor_to_timeframe(now - lookback, timeframe)
            end = floor_to_timeframe(now, timeframe)
            candidates = _candidate_adapters(
                adapter, fallbacks, instrument=instrument, timeframe=timeframe
            )
            if not candidates:
                message = (
                    f"No market data provider supports {instrument.market} "
                    f"{timeframe} for {instrument}."
                )
                logger.warning(
                    "Market data sync skipped %s %s: %s", instrument, timeframe, message
                )
                summary["failed"].append(
                    {
                        "instrument": str(instrument),
                        "timeframe": timeframe,
                        "error": message,
                    }
                )
                continue

            errors: list[str] = []
            result = None
            used_fallback = False
            for index, candidate in enumerate(candidates):
                try:
                    result = ingest_from_adapter(
                        adapter=candidate,
                        instrument=instrument,
                        timeframe=timeframe,
                        start=start,
                        end=end,
                    )
                except (MarketDataProviderError, ValueError) as exc:
                    if index == 0:
                        errors.append(str(exc))
                    else:
                        errors.append(f"fallback failed: {exc}")
                    continue
                used_fallback = candidate is not adapter
                break

            if result is None:
                message = "; ".join(errors)
                logger.warning(
                    "Market data sync failed for %s %s: %s",
                    instrument,
                    timeframe,
                    message,
                )
                summary["failed"].append(
                    {
                        "instrument": str(instrument),
                        "timeframe": timeframe,
                        "error": message,
                    }
                )
                continue

            if used_fallback:
                summary["fallback_used"] += 1
                logger.warning(
                    "Primary provider failed for %s %s; used fallback %s: %s",
                    instrument,
                    timeframe,
                    getattr(candidate, "provider_name", "adapter"),
                    errors[0] if errors else "not supported by primary",
                )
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


def sync_tracked_binance_candles(
    *,
    adapter: MarketDataAdapter,
    now: datetime,
    timeframes: Iterable[str] | None = None,
    lookback: timedelta | None = None,
    fallback_adapter: MarketDataAdapter | None = None,
    fallback_adapters: Iterable[MarketDataAdapter] | None = None,
) -> dict:
    """Fetch recent candles for every tracked Binance instrument.

    ``adapter`` is tried first. When it fails or does not support the
    instrument's market or timeframe, each fallback adapter that supports the
    request is tried in order (``fallback_adapter`` first, then
    ``fallback_adapters``).
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if timeframes is None:
        timeframes = settings.MARKET_DATA_SYNC_TIMEFRAMES
    if lookback is None:
        lookback = settings.MARKET_DATA_SYNC_LOOKBACK
    fallbacks: list[MarketDataAdapter] = []
    if fallback_adapter is not None:
        fallbacks.append(fallback_adapter)
    if fallback_adapters is not None:
        fallbacks.extend(fallback_adapters)
    instruments = Instrument.objects.filter(is_active=True, exchange__iexact="BINANCE")
    return _sync_tracked_candles(
        adapter=adapter,
        fallback_adapters=fallbacks,
        instruments=instruments,
        now=now,
        timeframes=list(timeframes),
        lookback=lookback,
    )


def sync_tracked_equities_candles(
    *,
    adapter: MarketDataAdapter,
    now: datetime,
    timeframes: Iterable[str] | None = None,
    lookback: timedelta | None = None,
    fallback_adapter: MarketDataAdapter | None = None,
    fallback_adapters: Iterable[MarketDataAdapter] | None = None,
) -> dict:
    """Fetch recent candles for every tracked equities instrument."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if timeframes is None:
        timeframes = settings.MARKET_DATA_SYNC_TIMEFRAMES
    if lookback is None:
        lookback = settings.MARKET_DATA_SYNC_LOOKBACK
    timeframes = [tf for tf in list(timeframes) if tf in {"1d", "1w", "1mo"}]
    fallbacks: list[MarketDataAdapter] = []
    if fallback_adapter is not None:
        fallbacks.append(fallback_adapter)
    if fallback_adapters is not None:
        fallbacks.extend(fallback_adapters)
    instruments = Instrument.objects.filter(is_active=True, market__in=EQUITIES_MARKETS)
    return _sync_tracked_candles(
        adapter=adapter,
        fallback_adapters=fallbacks,
        instruments=instruments,
        now=now,
        timeframes=timeframes,
        lookback=lookback,
    )


def _crypto_primary_name() -> str:
    return getattr(settings, "MARKET_DATA_CRYPTO_PROVIDER", "binance") or "binance"


def _equities_primary_name() -> str:
    return getattr(settings, "MARKET_DATA_EQUITIES_PROVIDER", "yahoo") or "yahoo"


def _fallback_adapters(
    primary_name: str, *, markets: Iterable[str]
) -> list[MarketDataAdapter]:
    """Build every capable failover adapter for ``markets``, best priority first."""
    if not getattr(settings, "MARKET_DATA_FALLBACK_ENABLED", True):
        return []
    specs = {}
    for market in markets:
        for spec in secondary_providers(primary_name, market=market, failover_only=True):
            specs.setdefault(spec.name, spec)
    ordered = sorted(specs.values(), key=lambda spec: (spec.priority, spec.name))
    return [create_adapter(spec.name) for spec in ordered]


@shared_task(ignore_result=True)
@scheduled_job
def sync_equities_candles() -> dict:
    """Scheduled task: sync recent equities candles from the configured provider."""
    primary_name = _equities_primary_name()
    summary = sync_tracked_equities_candles(
        adapter=create_adapter(primary_name),
        fallback_adapters=_fallback_adapters(primary_name, markets=EQUITIES_MARKETS),
        now=timezone.now(),
    )
    logger.info(
        "Equities candle sync finished: %d inserted, %d updated, %d rejected, "
        "%d failed, %d fallback",
        summary["inserted"],
        summary["updated"],
        summary["rejected"],
        len(summary["failed"]),
        summary["fallback_used"],
    )
    return summary


@shared_task(ignore_result=True)
@scheduled_job
def sync_binance_candles() -> dict:
    """Scheduled task: sync recent crypto candles with registry-selected failover."""
    primary_name = _crypto_primary_name()
    summary = sync_tracked_binance_candles(
        adapter=create_adapter(primary_name),
        fallback_adapters=_fallback_adapters(
            primary_name, markets=[Instrument.Market.CRYPTO]
        ),
        now=timezone.now(),
    )
    logger.info(
        "Binance candle sync finished: %d inserted, %d updated, %d rejected, "
        "%d failed, %d fallback",
        summary["inserted"],
        summary["updated"],
        summary["rejected"],
        len(summary["failed"]),
        summary["fallback_used"],
    )
    return summary


@shared_task(ignore_result=True)
@scheduled_job
def monitor_and_repair_market_data() -> dict:
    """Scheduled task: check quality, repair gaps and update incident history.

    Gap repair picks the repair adapter per instrument from the provider
    registry (see ``apps.markets.quality._default_repair_adapter``).
    """
    now = timezone.now()
    repair = bool(getattr(settings, "MARKET_DATA_REPAIR_ENABLED", True))
    checked = monitor_market_quality(now=now, adapter=None, repair=repair)
    return {"checked": checked}


@shared_task(ignore_result=True)
@scheduled_job
def cross_check_market_data() -> dict:
    """Scheduled task: compare stored candles with another capable provider.

    For each stored crypto timeframe the first registered provider other than
    the configured primary that supports the timeframe is used. A timeframe no
    second provider can serve is skipped rather than fetched with a provider
    that does not support it.
    """
    if not getattr(settings, "MARKET_DATA_CROSS_CHECK_ENABLED", True):
        return {"checked": 0, "mismatches": 0}
    now = timezone.now()
    lookback = getattr(settings, "MARKET_DATA_CROSS_CHECK_LOOKBACK", timedelta(days=2))
    tolerance = getattr(settings, "MARKET_DATA_CROSS_CHECK_TOLERANCE", 0.02)
    primary_name = _crypto_primary_name()
    adapters: dict[str, MarketDataAdapter] = {}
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
            specs = secondary_providers(
                primary_name,
                market=instrument.market,
                timeframe=timeframe,
                exchange=instrument.exchange,
                failover_only=False,
            )
            if not specs:
                continue
            name = specs[0].name
            if name not in adapters:
                adapters[name] = create_adapter(name)
            try:
                mismatches += cross_check_provider(
                    instrument,
                    timeframe,
                    adapters[name],
                    now=now,
                    lookback=lookback,
                    tolerance=tolerance,
                )
                checked += 1
            except Exception:  # noqa: BLE001 - one provider error must not stop checks.
                logger.exception(
                    "Market data cross-check failed for %s %s", instrument, timeframe
                )
    return {"checked": checked, "mismatches": mismatches}


@shared_task(ignore_result=True)
@scheduled_job
def check_market_providers() -> dict:
    """Scheduled task: probe every registered provider and alert on drift.

    Each provider is asked for a tiny recent window. The answer is validated
    against the adapter contract; a failing provider raises a service health
    alert in every active workspace (and a clean check resolves it).
    """
    if not getattr(settings, "MARKET_DATA_PROVIDER_CHECK_ENABLED", True):
        return {"checked": 0, "failed": 0, "providers": []}
    return check_provider_contracts(now=timezone.now())


def prune_old_candles() -> int:
    """Delete candles older than the retention window."""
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