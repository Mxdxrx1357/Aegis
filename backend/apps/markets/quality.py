"""Read-only quality checks for stored candles.

These checks help users judge whether a candle range is safe to backtest.
They never change data.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.utils import timezone

from .models import Candle

_BAR_SECONDS = {
    Candle.Timeframe.M1: 60,
    Candle.Timeframe.M5: 300,
    Candle.Timeframe.M15: 900,
    Candle.Timeframe.M30: 1800,
    Candle.Timeframe.H1: 3600,
    Candle.Timeframe.H4: 14400,
    Candle.Timeframe.D1: 86400,
    Candle.Timeframe.W1: 604800,
}

# A close-to-close move above this fraction is reported as a price jump.
PRICE_JUMP_THRESHOLD = Decimal("0.25")
MAX_SCANNED_CANDLES = 50000


def check_candle_quality(
    instrument,
    timeframe: str,
    *,
    now: datetime | None = None,
    jump_threshold: Decimal = PRICE_JUMP_THRESHOLD,
) -> dict:
    """Return a quality summary for stored candles of one instrument."""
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
        "price_jump_count": 0,
        "price_jump_samples": [],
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

    rows = list(
        queryset.values_list("timestamp", "close")[:MAX_SCANNED_CANDLES]
    )
    if bar_seconds is not None and len(rows) > 1:
        missing = 0
        for previous, current in zip(rows, rows[1:]):
            delta = int(
                (current[0].astimezone(dt_timezone.utc) - previous[0].astimezone(dt_timezone.utc)).total_seconds()
            )
            if delta > bar_seconds:
                missing += max(delta // bar_seconds - 1, 0)
        result["missing_candles"] = missing
        if missing:
            result["warnings"].append(f"{missing} expected candles are missing.")

    jumps = 0
    samples: list[str] = []
    previous_close = None
    for timestamp, close in rows:
        if previous_close is not None and previous_close > 0:
            change = abs(close / previous_close - Decimal("1"))
            if change > jump_threshold:
                jumps += 1
                if len(samples) < 5:
                    samples.append(_iso(timestamp))
        previous_close = close
    result["price_jump_count"] = jumps
    result["price_jump_samples"] = samples
    if jumps:
        threshold = format(jump_threshold * 100, "f")
        result["warnings"].append(
            f"{jumps} candles have a close-to-close move above {threshold}%."
        )

    result["status"] = "warning" if result["warnings"] else "ok"
    return result


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")
