"""On-demand refresh of recent candles from market data providers.

The price chart polls the candle endpoint with ``refresh=1``. Each refresh
pulls the few newest closed bars from the provider registered for the
instrument (Binance for crypto, Yahoo Finance or Stooq for equities) and stores
them through the same validation and revision path as the scheduled sync.

Calls are throttled per instrument and timeframe through the cache, so several
open charts do not multiply provider requests. Provider failures are reported
back to the caller and never break the stored-candle read. Only closed bars are
ingested; the bar still forming is left for the provider's next answer.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .adapters.registry import create_adapter, providers_for
from .ingestion import (
    _FIXED_TIMEFRAME_SECONDS,
    IngestionResult,
    adapter_source,
    floor_to_timeframe,
    ingest_candles,
)
from .models import Candle, Instrument
from .provenance import SEED_SOURCE

logger = logging.getLogger(__name__)

# Shortest time between two provider refreshes of the same instrument and
# timeframe. The chart polls more often than this; the extra polls just read
# the stored candles.
REFRESH_MIN_INTERVAL_SECONDS = 10
# How many closed bars behind the current one a refresh looks at, so a missed
# poll or a restarted worker is caught up on the next request.
REFRESH_LOOKBACK_BARS = 4
# How many bars of provider history are fetched when a generated demo series
# is replaced by real candles.
GENERATED_UPGRADE_BARS = 240
GENERATED_UPGRADE_DAILY_BARS = 180


def _primary_provider_name(instrument: Instrument) -> str:
    if instrument.market == Instrument.Market.CRYPTO:
        return getattr(settings, "MARKET_DATA_CRYPTO_PROVIDER", "binance")
    return getattr(settings, "MARKET_DATA_EQUITIES_PROVIDER", "yahoo")


def candidate_provider_names(instrument: Instrument, timeframe: str) -> list[str]:
    """Provider names able to serve this instrument and timeframe, best first.

    The configured primary provider for the instrument's market comes first,
    then the other capable providers in registry priority order.
    """
    names = [
        spec.name
        for spec in providers_for(
            market=instrument.market,
            timeframe=timeframe,
            exchange=instrument.exchange,
        )
    ]
    primary = str(_primary_provider_name(instrument) or "").strip().lower()
    if primary in names:
        names.remove(primary)
        names.insert(0, primary)
    return names


def _build_adapters(instrument: Instrument, timeframe: str, adapters=None) -> list:
    if adapters is not None:
        return list(adapters)
    return [create_adapter(name) for name in candidate_provider_names(instrument, timeframe)]


def _skip_reason(instrument: Instrument, timeframe: str) -> str | None:
    if timeframe not in _FIXED_TIMEFRAME_SECONDS:
        return "timeframe"
    if not candidate_provider_names(instrument, timeframe):
        return "unsupported"
    return None


def refresh_recent_candles(
    instrument: Instrument,
    timeframe: str,
    *,
    now: datetime | None = None,
    min_interval: float | None = None,
    adapters=None,
) -> dict:
    """Fetch and store the newest closed bars for one instrument and timeframe.

    Returns a summary dict: ``refreshed`` (bool), ``status`` (one of
    ``refreshed``, ``throttled``, ``timeframe``, ``unsupported``, ``error``),
    the provider name, inserted/updated row counts and an error message.
    """
    now = _aware(now or timezone.now())
    status = _skip_reason(instrument, timeframe)
    if status is not None:
        return _summary(status, error="No market data provider can refresh this series.")

    seconds = _FIXED_TIMEFRAME_SECONDS[timeframe]
    interval = REFRESH_MIN_INTERVAL_SECONDS if min_interval is None else min_interval
    cache_key = f"markets:live-refresh:{instrument.pk}:{timeframe}"
    if interval > 0:
        try:
            claimed = cache.add(cache_key, 1, timeout=max(1, int(interval)))
        except Exception:  # cache backend unavailable: refresh without throttling
            claimed = True
        if not claimed:
            return _summary("throttled")

    current_open = floor_to_timeframe(now, timeframe)
    start = current_open - timedelta(seconds=seconds * REFRESH_LOOKBACK_BARS)
    # Generated demo bars and provider bars do not share a price level, so
    # appending one to the other looks like a huge price jump at the seam (and
    # blocks paper fills). A refresh replaces a generated series with real
    # provider history instead of extending it.
    generated = Candle.objects.filter(
        instrument=instrument, timeframe=timeframe, source=SEED_SOURCE
    ).exists()
    upgrade_bars = (
        GENERATED_UPGRADE_DAILY_BARS
        if timeframe == Candle.Timeframe.D1
        else GENERATED_UPGRADE_BARS
    )
    errors: list[str] = []
    for adapter in _build_adapters(instrument, timeframe, adapters):
        if generated:
            try:
                history = fetch_candle_history(
                    instrument,
                    timeframe,
                    bars=upgrade_bars,
                    now=now,
                    adapters=[adapter],
                    replace=True,
                )
            except Exception as exc:  # provider errors, network errors, bad payloads
                errors.append(str(exc))
                continue
            if history.accepted == 0:
                errors.append(f"{adapter_source(adapter)} returned no history.")
                continue
            return _summary(
                "refreshed",
                provider=adapter_source(adapter),
                inserted=history.inserted,
                updated=history.updated,
                revised=history.revised,
            )
        try:
            records = adapter.fetch_candles(
                instrument=instrument,
                timeframe=timeframe,
                start=start,
                end=now,
            )
        except Exception as exc:  # provider errors, network errors, bad payloads
            errors.append(str(exc))
            continue
        closed = [record for record in records if record.timestamp < current_open]
        result = ingest_candles(
            instrument=instrument,
            timeframe=timeframe,
            records=closed,
            source=adapter_source(adapter),
        )
        return _summary(
            "refreshed",
            provider=adapter_source(adapter),
            inserted=result.inserted,
            updated=result.updated,
            revised=result.revised,
        )

    message = "; ".join(errors) or "No market data provider answered."
    logger.warning(
        "Live candle refresh failed for %s %s: %s", instrument, timeframe, message
    )
    return _summary("error", error=message[:300])


def fetch_candle_history(
    instrument: Instrument,
    timeframe: str,
    *,
    bars: int,
    now: datetime | None = None,
    adapters=None,
    replace: bool = False,
) -> IngestionResult:
    """Fetch and store the newest ``bars`` closed candles for one series.

    With ``replace=True`` the stored candles of that series that are not part
    of the fetched window are deleted in the same transaction, so the series
    becomes exactly the provider history. Nothing is deleted when the provider
    returns no bars. Raises ``ValueError`` when no provider supports the instrument and
    timeframe, and ``MarketDataProviderError`` (or another provider error)
    when every candidate provider fails. Returns the ingestion result.
    """
    if timeframe not in _FIXED_TIMEFRAME_SECONDS:
        raise ValueError(f"History backfill supports fixed timeframes, not {timeframe!r}.")
    if bars < 1:
        raise ValueError("bars must be at least 1.")
    now = _aware(now or timezone.now())
    seconds = _FIXED_TIMEFRAME_SECONDS[timeframe]
    last_closed_open = floor_to_timeframe(now, timeframe) - timedelta(seconds=seconds)
    start = last_closed_open - timedelta(seconds=seconds * (bars - 1))

    adapters = _build_adapters(instrument, timeframe, adapters)
    if not adapters:
        raise ValueError(
            f"No market data provider supports {instrument.market} {timeframe} "
            f"for {instrument}."
        )
    errors: list[str] = []
    for adapter in adapters:
        try:
            records = adapter.fetch_candles(
                instrument=instrument,
                timeframe=timeframe,
                start=start,
                end=last_closed_open,
            )
        except Exception as exc:  # try the next capable provider
            errors.append(str(exc))
            continue
        closed = [record for record in records if record.timestamp <= last_closed_open]
        if not replace:
            return ingest_candles(
                instrument=instrument,
                timeframe=timeframe,
                records=closed,
                source=adapter_source(adapter),
            )
        with transaction.atomic():
            if closed:
                Candle.objects.filter(
                    instrument=instrument, timeframe=timeframe
                ).exclude(timestamp__in=[record.timestamp for record in closed]).delete()
            return ingest_candles(
                instrument=instrument,
                timeframe=timeframe,
                records=closed,
                source=adapter_source(adapter),
            )
    raise RuntimeError("; ".join(errors) or "No market data provider answered.")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt_timezone.utc)
    return value.astimezone(dt_timezone.utc)


def _summary(
    status: str,
    *,
    provider: str | None = None,
    inserted: int = 0,
    updated: int = 0,
    revised: int = 0,
    error: str | None = None,
) -> dict:
    return {
        "status": status,
        "refreshed": status == "refreshed",
        "provider": provider,
        "inserted": inserted,
        "updated": updated,
        "revised": revised,
        "error": error,
    }
