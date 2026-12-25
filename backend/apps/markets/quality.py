"""Read-only quality checks for stored candles.

These checks help users judge whether candle data is safe for backtests and
paper fills. They never change data. The monitor reports stale candles, gaps,
duplicate bars, price outliers and clock drift (future timestamps).
"""

from datetime import datetime, timedelta, timezone as dt_timezone
import math
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from .models import (
    Candle,
    Instrument,
    InstrumentQualityState,
    MarketQualityIncident,
)

_BAR_SECONDS = {
    Candle.Timeframe.M1: 60,
    Candle.Timeframe.M5: 300,
    Candle.Timeframe.M15: 900,
    Candle.Timeframe.M30: 1800,
    Candle.Timeframe.H1: 3600,
    Candle.Timeframe.H4: 14400,
    Candle.Timeframe.D1: 86400,
    Candle.Timeframe.W1: 604800,
    Candle.Timeframe.MN1: 2592000,
}

# A close-to-close move above this fraction is reported as a price outlier.
PRICE_JUMP_THRESHOLD = Decimal("0.25")
# Future timestamps beyond this tolerance look like a source clock problem.
CLOCK_DRIFT_TOLERANCE_SECONDS = 300
MAX_SCANNED_CANDLES = 50000

STATUS_RANK = {"ok": 0, "warning": 1, "error": 2}


def _aggregate_status(statuses) -> str:
    status = "ok"
    for item in statuses:
        if STATUS_RANK.get(item, 0) > STATUS_RANK[status]:
            status = item
    return status


def check_candle_quality(
    instrument,
    timeframe: str,
    *,
    now: datetime | None = None,
    jump_threshold: Decimal = PRICE_JUMP_THRESHOLD,
    recent_bars: int | None = None,
) -> dict:
    """Return a quality summary for stored candles of one instrument.

    ``recent_bars`` limits the gap, duplicate and outlier checks to the newest
    bars. Stale and clock-drift checks always use the newest candle.
    """
    if timeframe not in Candle.Timeframe.values:
        raise ValueError(f"Unknown timeframe: {timeframe!r}")
    now = now or timezone.now()
    queryset = Candle.objects.filter(
        instrument=instrument, timeframe=timeframe
    ).order_by("timestamp")
    count = queryset.count()
    latest = queryset.order_by("-timestamp").values_list("timestamp", flat=True).first()
    result = {
        "instrument_id": str(instrument.id),
        "symbol": instrument.symbol,
        "exchange": instrument.exchange,
        "timeframe": timeframe,
        "status": "ok",
        "candle_count": count,
        "latest_timestamp": _iso(latest),
        "stale": False,
        "stale_after_seconds": None,
        "missing_candles": None,
        "duplicate_count": 0,
        "duplicate_samples": [],
        "price_jump_count": 0,
        "price_jump_samples": [],
        "invalid_value_count": 0,
        "invalid_value_samples": [],
        "outlier_count": 0,
        "outlier_samples": [],
        "clock_drift": False,
        "clock_drift_count": 0,
        "clock_drift_samples": [],
        "warnings": [],
    }
    if count == 0:
        result["status"] = "error"
        result["warnings"].append("No candles are stored for this instrument and timeframe.")
        return result

    bar_seconds = _BAR_SECONDS.get(timeframe)
    if bar_seconds is not None:
        stale_after = timedelta(seconds=max(2 * bar_seconds, 3600))
        result["stale_after_seconds"] = int(stale_after.total_seconds())
        age = now.astimezone(dt_timezone.utc) - latest.astimezone(dt_timezone.utc)
        if age > stale_after:
            result["stale"] = True
            result["warnings"].append("The newest candle is stale.")

    scan_limit = MAX_SCANNED_CANDLES
    if recent_bars is not None:
        scan_limit = max(1, min(int(recent_bars), MAX_SCANNED_CANDLES))
    rows = list(
        queryset.order_by("-timestamp").values_list(
            "timestamp", "open", "high", "low", "close", "volume"
        )[:scan_limit]
    )
    rows.reverse()

    if bar_seconds is not None and len(rows) > 1:
        missing = 0
        for previous, current in zip(rows, rows[1:]):
            delta = int(
                (
                    current[0].astimezone(dt_timezone.utc)
                    - previous[0].astimezone(dt_timezone.utc)
                ).total_seconds()
            )
            if delta > bar_seconds:
                missing += max(delta // bar_seconds - 1, 0)
        result["missing_candles"] = missing
        if missing:
            result["warnings"].append(f"{missing} expected candles are missing.")

    duplicate_count = 0
    duplicate_samples: list[str] = []
    seen_timestamps = set()
    for row in rows:
        timestamp = row[0]
        if timestamp in seen_timestamps:
            duplicate_count += 1
            if len(duplicate_samples) < 5:
                duplicate_samples.append(_iso(timestamp))
        seen_timestamps.add(timestamp)
    for previous, current in zip(rows, rows[1:]):
        if previous[1:] == current[1:]:
            duplicate_count += 1
            if len(duplicate_samples) < 5:
                duplicate_samples.append(_iso(current[0]))
    result["duplicate_count"] = duplicate_count
    result["duplicate_samples"] = duplicate_samples
    if duplicate_count:
        result["warnings"].append(
            f"{duplicate_count} duplicate or repeated candles were found."
        )

    invalid_count = 0
    invalid_samples: list[str] = []
    for timestamp, _open, _high, _low, close, volume in rows:
        values = (_open, _high, _low, close)
        if any(v is None for v in values):
            invalid_count += 1
            if len(invalid_samples) < 5:
                invalid_samples.append(_iso(timestamp))
            continue
        try:
            bad = False
            for v in values:
                if v is None:
                    bad = True
                    break
                try:
                    if not getattr(v, "is_finite", lambda: True)():
                        bad = True
                        break
                except (TypeError, ValueError):
                    pass
                if v <= 0:
                    bad = True
                    break
            if bad:
                invalid_count += 1
                if len(invalid_samples) < 5:
                    invalid_samples.append(_iso(timestamp))
                continue
            if volume is not None and volume < 0:
                invalid_count += 1
                if len(invalid_samples) < 5:
                    invalid_samples.append(_iso(timestamp))
        except Exception:  # noqa: BLE001
            invalid_count += 1
            if len(invalid_samples) < 5:
                invalid_samples.append(_iso(timestamp))
    result["invalid_value_count"] = invalid_count
    result["invalid_value_samples"] = invalid_samples
    if invalid_count:
        result["warnings"].append(
            f"{invalid_count} candles contain invalid or non-positive prices."
        )

    jumps = 0
    jump_samples: list[str] = []
    previous_close = None
    for timestamp, _open, _high, _low, close, _volume in rows:
        if previous_close is not None and previous_close > 0:
            change = abs(close / previous_close - Decimal("1"))
            if change > jump_threshold:
                jumps += 1
                if len(jump_samples) < 5:
                    jump_samples.append(_iso(timestamp))
        previous_close = close
    result["price_jump_count"] = jumps
    result["price_jump_samples"] = jump_samples
    result["outlier_count"] = jumps
    result["outlier_samples"] = jump_samples
    if jumps:
        threshold = format(jump_threshold * 100, "f")
        result["warnings"].append(
            f"{jumps} candles have a close-to-close move above {threshold}%."
        )

    drift_limit = now.astimezone(dt_timezone.utc) + timedelta(
        seconds=CLOCK_DRIFT_TOLERANCE_SECONDS
    )
    drift_samples: list[str] = []
    for row in rows:
        timestamp = row[0].astimezone(dt_timezone.utc)
        if timestamp > drift_limit:
            if len(drift_samples) < 5:
                drift_samples.append(_iso(row[0]))
    drift_count = sum(
        1
        for row in rows
        if row[0].astimezone(dt_timezone.utc) > drift_limit
    )
    result["clock_drift"] = drift_count > 0
    result["clock_drift_count"] = drift_count
    result["clock_drift_samples"] = drift_samples
    if drift_count:
        result["warnings"].append(
            "Candles are dated in the future. Check the source clock."
        )

    result["status"] = "warning" if result["warnings"] else "ok"
    return result


def paper_data_quality_error(instrument, timeframe: str, *, now: datetime | None = None) -> str | None:
    """Return a blocking message when recent candles are not safe for a fill."""
    if not settings.PAPER_DATA_QUALITY_BLOCK_ENABLED:
        return None
    state = InstrumentQualityState.objects.filter(
        instrument=instrument, timeframe=timeframe, is_blocked=True
    ).first()
    if state is not None:
        reason = state.last_warning or "The instrument is quarantined by the quality monitor."
        return f"Paper fills are blocked by a data quality problem: {reason}"
    recent_bars = max(2, int(settings.PAPER_QUALITY_RECENT_BARS))
    result = check_candle_quality(
        instrument, timeframe, now=now, recent_bars=recent_bars
    )
    if result["status"] == "ok":
        return None
    message = result["warnings"][0] if result["warnings"] else "Candle data is not valid."
    return f"Paper fills are blocked by a data quality problem: {message}"


def market_quality_status(*, now: datetime | None = None) -> dict:
    """Return a market-level and instrument-level quality summary."""
    now = now or timezone.now()
    instruments = list(
        Instrument.objects.filter(is_active=True).order_by("market", "symbol")
    )
    by_market: dict[str, list[dict]] = {}
    for instrument in instruments:
        timeframes = list(
            Candle.objects.filter(instrument=instrument)
            .values_list("timeframe", flat=True)
            .distinct()
            .order_by("timeframe")
        )
        if not timeframes:
            timeframes = [Candle.Timeframe.H1]
        checks = [
            check_candle_quality(instrument, timeframe, now=now)
            for timeframe in timeframes
        ]
        status = _aggregate_status(check["status"] for check in checks)
        warnings = [
            f"{check['timeframe']}: {warning}"
            for check in checks
            for warning in check["warnings"]
        ]
        states = {
            state.timeframe: state
            for state in InstrumentQualityState.objects.filter(instrument=instrument)
        }
        for check in checks:
            state = states.get(check["timeframe"])
            check["blocked"] = bool(state and state.is_blocked)
            check["incidents"] = list(
                MarketQualityIncident.objects.filter(
                    instrument=instrument,
                    timeframe=check["timeframe"],
                    status=MarketQualityIncident.Status.OPEN,
                ).values_list("reason", flat=True)
            )
        by_market.setdefault(instrument.market, []).append(
            {
                "instrument_id": str(instrument.id),
                "symbol": instrument.symbol,
                "exchange": instrument.exchange,
                "market": instrument.market,
                "status": status,
                "blocked": any(item.get("blocked") for item in checks),
                "warnings": warnings[:10],
                "timeframes": checks,
            }
        )
    markets = []
    for market, entries in sorted(by_market.items()):
        status = _aggregate_status(entry["status"] for entry in entries)
        markets.append(
            {
                "market": market,
                "status": status,
                "instrument_count": len(entries),
                "ok_count": sum(1 for entry in entries if entry["status"] == "ok"),
                "warning_count": sum(
                    1 for entry in entries if entry["status"] == "warning"
                ),
                "error_count": sum(
                    1 for entry in entries if entry["status"] == "error"
                ),
                "instruments": entries,
            }
        )
    return {
        "checked_at": _iso(now),
        "status": _aggregate_status(market["status"] for market in markets),
        "markets": markets,
    }


def quality_repair_window(instrument, timeframe: str, *, now: datetime | None = None):
    """Return the UTC window to refetch for a stale feed or missing bars."""
    bar_seconds = _BAR_SECONDS.get(timeframe)
    if bar_seconds is None:
        return None
    now = now or timezone.now()
    latest = (
        Candle.objects.filter(instrument=instrument, timeframe=timeframe)
        .order_by("-timestamp")
        .first()
    )
    if latest is None:
        return None
    latest_ts = latest.timestamp.astimezone(dt_timezone.utc)
    latest_floor = latest_ts.replace(
        minute=latest_ts.minute - latest_ts.minute % max(1, bar_seconds // 60),
        second=0,
        microsecond=0,
    ) if bar_seconds < 3600 else None
    end = _floor_time(now, timeframe)
    stale_after = timedelta(seconds=max(2 * bar_seconds, 3600))
    if now.astimezone(dt_timezone.utc) - latest_ts > stale_after:
        return latest_ts, end
    scan = max(2, int(getattr(settings, "PAPER_QUALITY_RECENT_BARS", 48)))
    rows = list(
        Candle.objects.filter(instrument=instrument, timeframe=timeframe)
        .order_by("-timestamp")[:scan]
    )
    rows.reverse()
    for previous, current in zip(rows, rows[1:]):
        delta = int((current.timestamp - previous.timestamp).total_seconds())
        if delta > bar_seconds:
            return previous.timestamp + timedelta(seconds=bar_seconds), end
    return None


def _floor_time(value: datetime, timeframe: str) -> datetime:
    from .ingestion import floor_to_timeframe

    return floor_to_timeframe(value, timeframe)


def _reasons_for_result(result: dict) -> dict[str, dict]:
    reasons = {}
    timeframe = result["timeframe"]
    symbol = result["symbol"]
    if result.get("stale"):
        reasons[MarketQualityIncident.Reason.STALE] = {
            "summary": f"{symbol} {timeframe}: newest candle is stale.",
            "details": {"latest_timestamp": result.get("latest_timestamp")},
        }
    if result.get("missing_candles"):
        reasons[MarketQualityIncident.Reason.MISSING_DATA] = {
            "summary": f"{symbol} {timeframe}: {result['missing_candles']} candles are missing.",
            "details": {"missing_candles": result["missing_candles"]},
        }
    if result.get("duplicate_count"):
        reasons[MarketQualityIncident.Reason.DUPLICATE] = {
            "summary": f"{symbol} {timeframe}: {result['duplicate_count']} duplicate bars were found.",
            "details": {"samples": result.get("duplicate_samples", [])},
        }
    if result.get("outlier_count"):
        reasons[MarketQualityIncident.Reason.OUTLIER] = {
            "summary": f"{symbol} {timeframe}: {result['outlier_count']} price outliers were found.",
            "details": {"samples": result.get("outlier_samples", [])},
        }
    if result.get("clock_drift"):
        reasons[MarketQualityIncident.Reason.CLOCK_DRIFT] = {
            "summary": f"{symbol} {timeframe}: candles are dated in the future.",
            "details": {"samples": result.get("clock_drift_samples", [])},
        }
    if result["status"] == "error" and not result.get("candle_count"):
        reasons[MarketQualityIncident.Reason.MISSING_DATA] = {
            "summary": f"{symbol} {timeframe}: no candles are stored.",
            "details": {"candle_count": 0},
        }
    return reasons


def record_quality_result(instrument, timeframe: str, result: dict, *, now=None) -> InstrumentQualityState:
    now = now or timezone.now()
    reasons = _reasons_for_result(result)
    state, _ = InstrumentQualityState.objects.update_or_create(
        instrument=instrument,
        timeframe=timeframe,
        defaults={
            "status": result["status"],
            "is_blocked": result["status"] != "ok",
            "last_warning": (
                result["warnings"][0][:500] if result.get("warnings") else ""
            ),
            "last_checked_at": now,
        },
    )
    for reason, data in reasons.items():
        incident = MarketQualityIncident.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            reason=reason,
            status__in=[
                MarketQualityIncident.Status.OPEN,
                MarketQualityIncident.Status.MUTED,
            ],
        ).order_by("-opened_at", "-id").first()
        if incident is None:
            MarketQualityIncident.objects.create(
                instrument=instrument,
                timeframe=timeframe,
                reason=reason,
                summary=data["summary"][:250],
                details=data["details"],
                last_seen_at=now,
            )
        elif incident.status == MarketQualityIncident.Status.MUTED:
            if incident.muted_until is not None and incident.muted_until <= now:
                incident.status = MarketQualityIncident.Status.OPEN
                incident.muted_until = None
                incident.resolved_at = None
                incident.last_seen_at = now
                incident.save(
                    update_fields=["status", "muted_until", "resolved_at", "last_seen_at"]
                )
            else:
                MarketQualityIncident.objects.filter(pk=incident.pk).update(last_seen_at=now)
        elif incident.summary != data["summary"][:250] or incident.details != data["details"]:
            incident.summary = data["summary"][:250]
            incident.details = data["details"]
            incident.last_seen_at = now
            incident.save(update_fields=["summary", "details", "last_seen_at"])
        else:
            MarketQualityIncident.objects.filter(pk=incident.pk).update(last_seen_at=now)
    open_incidents = MarketQualityIncident.objects.filter(
        instrument=instrument,
        timeframe=timeframe,
        status=MarketQualityIncident.Status.OPEN,
    )
    for incident in open_incidents:
        if incident.reason not in reasons:
            incident.status = MarketQualityIncident.Status.RESOLVED
            incident.resolved_at = now
            incident.save(update_fields=["status", "resolved_at"])
    return state


def _raise_quality_alerts(instrument, timeframe: str, result: dict, *, now=None) -> None:
    if result["status"] == "ok":
        return
    from apps.workspaces.models import Alert, Workspace
    from apps.workspaces.services import raise_alert, resolve_alerts

    now = now or timezone.now()
    warnings = result.get("warnings") or []
    summary = f"Market data quality issue: {instrument.symbol} {timeframe}"
    detail = "; ".join(warnings[:5])
    source_id = f"{instrument.id}:{timeframe}"
    for workspace in Workspace.objects.filter(is_active=True):
        raise_alert(
            workspace=workspace,
            kind=Alert.Kind.DATA_QUALITY,
            summary=summary,
            detail=detail,
            source_type="market_quality",
            source_id=source_id,
        )
    # Resolve is called separately by callers when a later check is clean.


def _resolve_quality_alerts(instrument, timeframe: str) -> None:
    from apps.workspaces.models import Alert, Workspace
    from apps.workspaces.services import resolve_alerts

    source_id = f"{instrument.id}:{timeframe}"
    for workspace in Workspace.objects.filter(is_active=True):
        resolve_alerts(
            workspace=workspace,
            source_type="market_quality",
            source_id=source_id,
            kind=Alert.Kind.DATA_QUALITY,
        )


def evaluate_market_quality(
    instrument,
    timeframe: str,
    *,
    now: datetime | None = None,
    adapter=None,
    repair: bool = False,
) -> dict:
    """Check one instrument timeframe, optionally repair gaps and record incidents."""
    now = now or timezone.now()
    recent_bars = max(2, int(getattr(settings, "PAPER_QUALITY_RECENT_BARS", 48)))
    result = check_candle_quality(instrument, timeframe, now=now, recent_bars=recent_bars)
    if repair and result["status"] != "ok" and (
        result.get("stale") or result.get("missing_candles")
    ):
        window = quality_repair_window(instrument, timeframe, now=now)
        if window is not None:
            try:
                from .ingestion import ingest_from_adapter

                repair_adapter = adapter or _default_repair_adapter(instrument)
                ingest_from_adapter(
                    adapter=repair_adapter,
                    instrument=instrument,
                    timeframe=timeframe,
                    start=window[0],
                    end=window[1],
                )
                result = check_candle_quality(
                    instrument, timeframe, now=now, recent_bars=recent_bars
                )
            except Exception:  # noqa: BLE001 - keep the incident open on repair failure.
                import logging

                logging.getLogger(__name__).exception(
                    "Could not repair market data for %s %s", instrument, timeframe
                )
    state = record_quality_result(instrument, timeframe, result, now=now)
    result["blocked"] = state.is_blocked
    result["incidents"] = list(
        MarketQualityIncident.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            status=MarketQualityIncident.Status.OPEN,
        ).values_list("reason", flat=True)
    )
    if result["status"] == "ok":
        _resolve_quality_alerts(instrument, timeframe)
    else:
        _raise_quality_alerts(instrument, timeframe, result, now=now)
    return result


def _default_repair_adapter(instrument):
    from .adapters.binance import BinanceSpotAdapter
    from .adapters.kraken import KrakenSpotAdapter

    if (instrument.exchange or "").upper() == "BINANCE":
        return BinanceSpotAdapter()
    if instrument.market == Instrument.Market.CRYPTO:
        return KrakenSpotAdapter()
    raise RuntimeError("No market data repair provider is configured for this instrument.")


def monitor_market_quality(*, now: datetime | None = None, adapter=None, repair: bool = False) -> int:
    """Check every active instrument timeframe used by stored candles."""
    now = now or timezone.now()
    checked = 0
    for instrument in Instrument.objects.filter(is_active=True):
        timeframes = list(
            Candle.objects.filter(instrument=instrument)
            .values_list("timeframe", flat=True)
            .distinct()
        )
        for timeframe in timeframes:
            evaluate_market_quality(
                instrument, timeframe, now=now, adapter=adapter, repair=repair
            )
            checked += 1
    return checked


def record_provider_mismatch(instrument, timeframe: str, *, details: dict, now=None):
    now = now or timezone.now()
    reason = MarketQualityIncident.Reason.PROVIDER_MISMATCH
    summary = f"{instrument.symbol} {timeframe}: provider prices differ."
    incident = MarketQualityIncident.objects.filter(
        instrument=instrument,
        timeframe=timeframe,
        reason=reason,
        status=MarketQualityIncident.Status.OPEN,
    ).first()
    if incident is None:
        MarketQualityIncident.objects.create(
            instrument=instrument,
            timeframe=timeframe,
            reason=reason,
            summary=summary,
            details=details,
            last_seen_at=now,
        )
    else:
        incident.summary = summary
        incident.details = details
        incident.last_seen_at = now
        incident.save(update_fields=["summary", "details", "last_seen_at"])
    state, _ = InstrumentQualityState.objects.get_or_create(
        instrument=instrument, timeframe=timeframe
    )
    state.is_blocked = True
    state.status = "warning"
    state.last_warning = summary[:500]
    state.last_checked_at = now
    state.save(update_fields=["is_blocked", "status", "last_warning", "last_checked_at", "updated_at"])
    _raise_quality_alerts(instrument, timeframe, {"status": "warning", "warnings": [summary]}, now=now)


def cross_check_provider(
    instrument,
    timeframe: str,
    adapter,
    *,
    now: datetime | None = None,
    lookback: timedelta | None = None,
    tolerance: Decimal | None = None,
) -> int:
    """Compare stored candle closes with a second provider and flag differences."""
    from .ingestion import floor_to_timeframe

    now = now or timezone.now()
    lookback = lookback or timedelta(days=2)
    tolerance = tolerance if tolerance is not None else Decimal(str(getattr(settings, "MARKET_DATA_CROSS_CHECK_TOLERANCE", 0.02)))
    end = floor_to_timeframe(now, timeframe)
    start = floor_to_timeframe(now - lookback, timeframe)
    records = list(adapter.fetch_candles(instrument=instrument, timeframe=timeframe, start=start, end=end))
    provider_closes = {record.timestamp: record.close for record in records}
    stored = dict(
        Candle.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            timestamp__in=list(provider_closes),
        ).values_list("timestamp", "close")
    )
    mismatches = []
    for timestamp, provider_close in provider_closes.items():
        stored_close = stored.get(timestamp)
        if stored_close is None or stored_close <= 0:
            continue
        difference = abs(provider_close / stored_close - Decimal("1"))
        if difference > tolerance:
            mismatches.append(
                {
                    "timestamp": timestamp.isoformat(),
                    "stored_close": format(stored_close, "f"),
                    "provider_close": format(provider_close, "f"),
                    "difference": float(difference),
                }
            )
    if mismatches:
        record_provider_mismatch(
            instrument,
            timeframe,
            details={"checked": len(provider_closes), "mismatches": mismatches[:10]},
            now=now,
        )
    return len(mismatches)


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")
