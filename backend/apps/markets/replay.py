"""Deterministic historical replay of stored candles.

The purpose of replay is to turn stored rows into a byte-for-byte reproducible
stream. Two replays with the same filters and the same stored data produce the
same bar order, the same canonical JSON lines and the same SHA-256 digest.

Rules
-----
- Only stored ``Candle`` rows are read. Replay never touches the network and
  never writes to the database.
- Bars are ordered by ascending timestamp. The unique constraint on
  ``(instrument, timeframe, timestamp)`` makes that order total.
- Timestamps are rendered in UTC with a trailing ``Z``.
- Prices and volume are rendered as plain decimals without exponents or
  trailing zeros, independent of the database's decimal scale.
- A bar carries its current OHLCV values plus ``source`` and ``revision``.
  Revisions are the current provenance of the row; replay does not rebuild
  earlier values.
- The digest is the SHA-256 of the canonical JSON lines joined by ``"\n"``
  with no trailing newline. It covers exactly what ``--format jsonl`` prints.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from typing import Iterator

from .ingestion import _FIXED_TIMEFRAME_SECONDS
from .models import Candle, Instrument

DIGEST_ALGORITHM = "sha256"
MAX_REPORTED_GAPS = 100


class ReplayError(ValueError):
    """Raised when replay arguments are invalid."""


def canonical_decimal(value: Decimal) -> str:
    """Render a decimal as plain text without exponent or trailing zeros."""
    text = format(Decimal(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def canonical_timestamp(value: datetime) -> str:
    """Render an aware datetime as UTC ISO-8601 with a trailing Z."""
    if value.tzinfo is None:
        raise ReplayError("Replay timestamps must be timezone-aware.")
    return value.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json(payload: dict) -> str:
    """Serialize a replay object with stable key order and separators."""
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _bar_payload(row: dict) -> dict:
    return {
        "timestamp": canonical_timestamp(row["timestamp"]),
        "open": canonical_decimal(row["open"]),
        "high": canonical_decimal(row["high"]),
        "low": canonical_decimal(row["low"]),
        "close": canonical_decimal(row["close"]),
        "volume": canonical_decimal(row["volume"]),
        "source": row["source"],
        "revision": row["revision"],
    }


def _normalize_bound(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ReplayError(f"{name} must be timezone-aware.")
    return value.astimezone(dt_timezone.utc)


def _validate_timeframe(timeframe: str) -> None:
    if timeframe not in Candle.Timeframe.values:
        raise ReplayError(f"Unknown timeframe: {timeframe!r}")


def iter_replay_bars(
    instrument: Instrument,
    timeframe: str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    source: str | None = None,
) -> Iterator[dict]:
    """Yield canonical bar dictionaries in ascending timestamp order."""
    _validate_timeframe(timeframe)
    start = _normalize_bound(start, "start")
    end = _normalize_bound(end, "end")
    if start is not None and end is not None and start > end:
        raise ReplayError("start must not be after end.")

    queryset = Candle.objects.filter(instrument=instrument, timeframe=timeframe)
    if start is not None:
        queryset = queryset.filter(timestamp__gte=start)
    if end is not None:
        queryset = queryset.filter(timestamp__lte=end)
    if source is not None:
        queryset = queryset.filter(source=source)
    queryset = queryset.order_by("timestamp").values(
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "revision",
    )
    for row in queryset.iterator(chunk_size=2000):
        yield _bar_payload(row)


def _missing_between(previous: datetime, current: datetime, timeframe: str) -> int:
    if timeframe in _FIXED_TIMEFRAME_SECONDS:
        seconds = _FIXED_TIMEFRAME_SECONDS[timeframe]
        delta = int((current - previous).total_seconds())
        return max(delta // seconds - 1, 0)
    if timeframe == Candle.Timeframe.W1:
        return max((current.date() - previous.date()).days // 7 - 1, 0)
    # Month bars: both timestamps are on day 1 at 00:00 UTC.
    months = (current.year - previous.year) * 12 + (current.month - previous.month)
    return max(months - 1, 0)


@dataclass
class ReplayResult:
    instrument_id: str
    symbol: str
    exchange: str
    timeframe: str
    start: datetime | None
    end: datetime | None
    source: str | None
    bars: list[dict] = field(default_factory=list)
    digest: str = ""
    missing_bars: int = 0
    gap_count: int = 0
    gaps: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    revised_bar_count: int = 0

    @property
    def bar_count(self) -> int:
        return len(self.bars)

    @property
    def digest_algorithm(self) -> str:
        return DIGEST_ALGORITHM

    def summary(self) -> dict:
        return {
            "instrument": {
                "id": self.instrument_id,
                "exchange": self.exchange,
                "symbol": self.symbol,
            },
            "timeframe": self.timeframe,
            "filters": {
                "start": canonical_timestamp(self.start) if self.start else None,
                "end": canonical_timestamp(self.end) if self.end else None,
                "source": self.source,
            },
            "bar_count": self.bar_count,
            "first_timestamp": self.bars[0]["timestamp"] if self.bars else None,
            "last_timestamp": self.bars[-1]["timestamp"] if self.bars else None,
            "missing_bars": self.missing_bars,
            "gap_count": self.gap_count,
            "gaps": list(self.gaps),
            "gap_list_truncated": self.gap_count > len(self.gaps),
            "sources": list(self.sources),
            "revised_bar_count": self.revised_bar_count,
            "digest_algorithm": DIGEST_ALGORITHM,
            "digest": self.digest,
        }


def replay_candles(
    instrument: Instrument,
    timeframe: str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    source: str | None = None,
) -> ReplayResult:
    """Replay stored candles for one instrument and timeframe.

    ``start`` and ``end`` are inclusive. ``source`` filters on the exact stored
    label. Missing bars are counted only between the first and last replayed
    bar, so a range that starts later than stored history does not report the
    skipped leading bars as a gap.
    """
    _validate_timeframe(timeframe)
    start_bound = _normalize_bound(start, "start")
    end_bound = _normalize_bound(end, "end")
    if start_bound is not None and end_bound is not None and start_bound > end_bound:
        raise ReplayError("start must not be after end.")

    result = ReplayResult(
        instrument_id=str(instrument.id),
        symbol=instrument.symbol,
        exchange=instrument.exchange,
        timeframe=timeframe,
        start=start_bound,
        end=end_bound,
        source=source,
    )
    hasher = hashlib.sha256()
    sources: set[str] = set()
    previous_dt: datetime | None = None
    previous_ts: str | None = None

    for bar in iter_replay_bars(
        instrument,
        timeframe,
        start=start_bound,
        end=end_bound,
        source=source,
    ):
        line = canonical_json(bar)
        if result.bars:
            hasher.update(b"\n")
        hasher.update(line.encode("utf-8"))
        result.bars.append(bar)
        sources.add(bar["source"])
        if bar["revision"] > 1:
            result.revised_bar_count += 1

        current_dt = datetime.strptime(bar["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt_timezone.utc
        )
        if previous_dt is not None and previous_ts is not None:
            missing = _missing_between(previous_dt, current_dt, timeframe)
            if missing > 0:
                result.missing_bars += missing
                result.gap_count += 1
                if len(result.gaps) < MAX_REPORTED_GAPS:
                    result.gaps.append(
                        {
                            "after": previous_ts,
                            "before": bar["timestamp"],
                            "missing": missing,
                        }
                    )
        previous_dt = current_dt
        previous_ts = bar["timestamp"]

    result.digest = hasher.hexdigest()
    result.sources = sorted(sources)
    return result
