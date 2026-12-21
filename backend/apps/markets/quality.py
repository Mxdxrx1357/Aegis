"""Read-only quality checks for stored candles.

These checks help users judge whether candle data is safe for backtests and
paper fills. They never change data. The monitor reports stale candles, gaps,
duplicate bars, price outliers and clock drift (future timestamps).
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from .models import Candle, Instrument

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
        by_market.setdefault(instrument.market, []).append(
            {
                "instrument_id": str(instrument.id),
                "symbol": instrument.symbol,
                "exchange": instrument.exchange,
                "market": instrument.market,
                "status": status,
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


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")
