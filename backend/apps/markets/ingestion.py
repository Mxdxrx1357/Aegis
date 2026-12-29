"""Market data ingestion.

How it fits together
--------------------
- A ``MarketDataAdapter`` fetches candles from one source (a CSV file, an
  exchange API, a vendor export) and returns ``CandleRecord`` rows. Adapters do
  not touch the database.
- ``ingest_candles`` validates rows, removes duplicates inside the batch and
  writes the result with one bulk upsert on ``(instrument, timeframe,
  timestamp)``. A repeated delivery updates the row; it does not fail.
- Invalid rows are not written. Each one is reported in the result with a
  reason, so callers can log or alert on it.

All timestamps are timezone-aware UTC and mark the start of the bar.
"""

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable, Protocol, runtime_checkable

from django.db import transaction
from django.dispatch import Signal

from .models import Candle, CandleRevision, Instrument

# Sent after a transaction commits with newly inserted candles. Receivers get
# ``instrument_id``, ``timeframe`` and ``timestamps``.
candles_ingested = Signal()

# Timeframe to bar length. "1w" and "1mo" are not fixed lengths, so they have
# their own alignment rules below.
_FIXED_TIMEFRAME_SECONDS = {
    Candle.Timeframe.M1: 60,
    Candle.Timeframe.M5: 300,
    Candle.Timeframe.M15: 900,
    Candle.Timeframe.M30: 1800,
    Candle.Timeframe.H1: 3600,
    Candle.Timeframe.H4: 14400,
    Candle.Timeframe.D1: 86400,
}


@dataclass(frozen=True)
class CandleRecord:
    """One candle row before validation and storage."""

    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal("0")


@dataclass(frozen=True)
class RejectedRow:
    """A row that failed validation. ``index`` is the position in the input."""

    index: int
    reason: str
    timestamp: datetime | None = None


@dataclass
class IngestionResult:
    inserted: int = 0
    updated: int = 0
    revised: int = 0
    rejected: list[RejectedRow] = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return self.inserted + self.updated


@runtime_checkable
class MarketDataAdapter(Protocol):
    """Contract every market data source satisfies, built-in or third-party.

    ``fetch_candles`` returns the bars for one instrument and timeframe whose
    start times fall inside the inclusive window ``[start, end]``:

    - a list of :class:`CandleRecord` values, oldest first, one per timestamp;
    - timestamps are timezone-aware UTC and sit on the timeframe grid
      (``is_aligned``), so every returned row passes ``validate_record``;
    - rows outside the requested window are not returned, even when the
      provider sends them;
    - the adapter does not write to the database (``ingest_from_adapter`` or
      ``ingest_candles`` stores the rows);
    - an unsupported instrument or timeframe raises ``ValueError``; adapters
      should prefer :class:`ProviderNotSupportedError`;
    - a failed or unusable provider answer raises
      ``MarketDataProviderError`` (``apps.markets.adapters``);
    - ``provider_name`` labels the rows for provenance (``adapter_source``).
    """

    provider_name: str

    def fetch_candles(
        self,
        *,
        instrument: Instrument,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]: ...


class ProviderNotSupportedError(ValueError):
    """Raised when an adapter cannot serve the requested instrument or timeframe."""


def is_aligned(timestamp: datetime, timeframe: str) -> bool:
    """Return True when ``timestamp`` sits on the bar grid of ``timeframe``.

    - Minute and hour bars must start on a whole multiple of the bar length
      from midnight UTC.
    - Day bars must start at 00:00 UTC.
    - Week bars must start on Monday 00:00 UTC.
    - Month bars must start on day 1 at 00:00 UTC.
    """
    if timestamp.tzinfo is None:
        return False
    ts = timestamp.astimezone(dt_timezone.utc)
    if ts.second != 0 or ts.microsecond != 0:
        return False

    seconds = _FIXED_TIMEFRAME_SECONDS.get(timeframe)
    if seconds is not None:
        midnight = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        return int((ts - midnight).total_seconds()) % seconds == 0

    if timeframe == Candle.Timeframe.W1:
        return ts.weekday() == 0 and ts.hour == 0 and ts.minute == 0
    if timeframe == Candle.Timeframe.MN1:
        return ts.day == 1 and ts.hour == 0 and ts.minute == 0
    return False


def floor_to_timeframe(timestamp: datetime, timeframe: str) -> datetime:
    """Return the start of the ``timeframe`` bar that contains ``timestamp``.

    The result is timezone-aware UTC and sits on the same grid that
    ``is_aligned`` checks.
    """
    if timestamp.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    if timeframe not in Candle.Timeframe.values:
        raise ValueError(f"Unknown timeframe: {timeframe!r}")
    ts = timestamp.astimezone(dt_timezone.utc)
    midnight = ts.replace(hour=0, minute=0, second=0, microsecond=0)

    seconds = _FIXED_TIMEFRAME_SECONDS.get(timeframe)
    if seconds is not None:
        elapsed = int((ts - midnight).total_seconds())
        return midnight + timedelta(seconds=elapsed - elapsed % seconds)
    if timeframe == Candle.Timeframe.W1:
        return midnight - timedelta(days=midnight.weekday())
    return midnight.replace(day=1)


def validate_record(record: CandleRecord, timeframe: str) -> str | None:
    """Return a reason string when ``record`` is invalid, else None."""
    timestamp = record.timestamp
    if not isinstance(timestamp, datetime):
        return "timestamp is missing"
    if timestamp.tzinfo is None:
        return "timestamp must include a timezone"
    if not is_aligned(timestamp, timeframe):
        return f"timestamp is not aligned to the {timeframe} grid"

    prices = {
        "open": record.open,
        "high": record.high,
        "low": record.low,
        "close": record.close,
    }
    for name, value in prices.items():
        if not isinstance(value, Decimal):
            return f"{name} must be a Decimal"
        if value <= 0:
            return f"{name} must be greater than zero"
    if record.low > record.open or record.low > record.close or record.low > record.high:
        return "low must not exceed open, close or high"
    if record.high < record.open or record.high < record.close:
        return "high must be at least open and close"

    if not isinstance(record.volume, Decimal):
        return "volume must be a Decimal"
    if record.volume < 0:
        return "volume cannot be negative"
    return None


def _clean_source(value) -> str:
    if value is None:
        return ""
    return str(value).strip()[:80]


def adapter_source(adapter) -> str:
    """Return the provider label an adapter publishes, if any.

    Adapters may set ``provider_name`` (for example ``binance`` or ``kraken``).
    Adapters without one store an empty source unless the caller passes one.
    """
    return _clean_source(getattr(adapter, "provider_name", ""))


def ingest_candles(
    *,
    instrument: Instrument,
    timeframe: str,
    records: Iterable[CandleRecord],
    corporate_actions=None,
    apply_adjustments: bool = True,
    source: str = "",
) -> IngestionResult:
    """Validate and upsert candles for one instrument and timeframe.

    Rules:
    - Rows are validated with ``validate_record``. Invalid rows go to
      ``result.rejected`` and are not written.
    - If the same timestamp appears more than once in the batch, the last row
      wins.
    - A row that matches an existing ``(instrument, timeframe, timestamp)``
      updates the existing row instead of inserting a new one.
    - ``source`` labels the writer, for example ``binance`` or
      ``binance:stream``. When new values replace existing values, the old
      values are copied to ``CandleRevision`` and ``Candle.revision``
      increments. Re-delivering identical values creates no revision row.
    """
    if timeframe not in Candle.Timeframe.values:
        raise ValueError(f"Unknown timeframe: {timeframe!r}")

    source = _clean_source(source)
    records = list(records)

    # Corporate actions change the meaning of prices recorded before the
    # ex-date. Apply them before validation so adjusted rows are stored.
    # Pass apply_adjustments=False (or corporate_actions=[]) to keep raw data.
    if apply_adjustments:
        if corporate_actions is None:
            try:
                corporate_actions = list(instrument.corporate_actions.all())
            except Exception:  # pragma: no cover - defensive for non-model objects
                corporate_actions = []
        if corporate_actions:
            from .corporate_actions import apply_corporate_actions

            records = apply_corporate_actions(records, corporate_actions)

    result = IngestionResult()
    unique: dict[datetime, CandleRecord] = {}

    for index, record in enumerate(records):
        reason = validate_record(record, timeframe)
        if reason is not None:
            ts = record.timestamp if isinstance(record.timestamp, datetime) else None
            result.rejected.append(RejectedRow(index=index, reason=reason, timestamp=ts))
            continue
        timestamp = record.timestamp.astimezone(dt_timezone.utc)
        unique[timestamp] = CandleRecord(
            timestamp=timestamp,
            open=record.open,
            high=record.high,
            low=record.low,
            close=record.close,
            volume=record.volume,
        )

    if not unique:
        return result

    existing = {
        row["timestamp"]: row
        for row in Candle.objects.filter(
            instrument=instrument,
            timeframe=timeframe,
            timestamp__in=list(unique),
        ).values(
            "id",
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "source",
            "revision",
        )
    }

    objects = []
    revisions = []
    journal_bars = []
    revised = 0
    for timestamp, record in sorted(unique.items()):
        current = existing.get(timestamp)
        if current is None:
            objects.append(
                Candle(
                    instrument=instrument,
                    timeframe=timeframe,
                    timestamp=timestamp,
                    open=record.open,
                    high=record.high,
                    low=record.low,
                    close=record.close,
                    volume=record.volume,
                    source=source,
                    revision=1,
                )
            )
            journal_bars.append(
                {
                    "timestamp": timestamp,
                    "open": record.open,
                    "high": record.high,
                    "low": record.low,
                    "close": record.close,
                    "volume": record.volume,
                    "source": source,
                    "revision": 1,
                    "action": "inserted",
                }
            )
            continue

        values = {
            "open": record.open,
            "high": record.high,
            "low": record.low,
            "close": record.close,
            "volume": record.volume,
        }
        changed = any(current[name] != value for name, value in values.items())
        if changed:
            row_source = source or current["source"]
            revised += 1
            revision = current["revision"] + 1
            revisions.append(
                CandleRevision(
                    candle_id=current["id"],
                    revision=current["revision"],
                    source=current["source"],
                    open=current["open"],
                    high=current["high"],
                    low=current["low"],
                    close=current["close"],
                    volume=current["volume"],
                    replaced_by_source=row_source,
                )
            )
        else:
            # Identical values keep the original provenance; a blank legacy
            # source is filled in without counting as a data revision.
            row_source = current["source"] or source
            revision = current["revision"]
        objects.append(
            Candle(
                instrument=instrument,
                timeframe=timeframe,
                timestamp=timestamp,
                source=row_source,
                revision=revision,
                **values,
            )
        )
        journal_bars.append(
            {
                "timestamp": timestamp,
                "open": record.open,
                "high": record.high,
                "low": record.low,
                "close": record.close,
                "volume": record.volume,
                "source": row_source,
                "revision": revision,
                "action": "revised" if changed else "unchanged",
            }
        )

    with transaction.atomic():
        Candle.objects.bulk_create(
            objects,
            update_conflicts=True,
            unique_fields=["instrument", "timeframe", "timestamp"],
            update_fields=[
                "open",
                "high",
                "low",
                "close",
                "volume",
                "source",
                "revision",
                "updated_at",
            ],
        )
        if revisions:
            CandleRevision.objects.bulk_create(revisions)
        inserted_count = sum(1 for ts in unique if ts not in existing)
        if inserted_count or revised:
            # Journal what Aegis saw: one event per effective batch, keyed by
            # its canonical content so an identical redelivery is a no-op.
            from apps.journal.services import json_safe, record_event

            journal_payload = {
                "instrument_id": str(instrument.id),
                "exchange": instrument.exchange,
                "symbol": instrument.symbol,
                "timeframe": timeframe,
                "bars": journal_bars,
                "inserted": inserted_count,
                "revised": revised,
                "received": len(unique),
            }
            key_digest = hashlib.sha256(
                json.dumps(
                    json_safe(journal_payload), sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
            ).hexdigest()[:32]
            record_event(
                event_type="market.candles.ingested",
                source="markets",
                event_key=f"candles:{instrument.id}:{timeframe}:{key_digest}",
                occurred_at=max(unique),
                aggregate_type="market_instrument",
                aggregate_id=str(instrument.id),
                payload=journal_payload,
            )

    result.inserted = sum(1 for ts in unique if ts not in existing)
    result.updated = len(unique) - result.inserted
    result.revised = revised
    new_timestamps = sorted(ts for ts in unique if ts not in existing)
    if new_timestamps:
        instrument_id = instrument.id
        ingested_timeframe = timeframe
        transaction.on_commit(
            lambda: candles_ingested.send(
                sender=ingest_candles,
                instrument_id=instrument_id,
                timeframe=ingested_timeframe,
                timestamps=new_timestamps,
            )
        )
    return result


def ingest_from_adapter(
    *,
    adapter: MarketDataAdapter,
    instrument: Instrument,
    timeframe: str,
    start: datetime,
    end: datetime,
    corporate_actions=None,
    apply_adjustments: bool = True,
    source: str | None = None,
) -> IngestionResult:
    """Fetch candles from ``adapter`` and ingest them.

    The stored source is ``source`` when given, else the adapter's
    ``provider_name``, else empty.
    """
    records = adapter.fetch_candles(
        instrument=instrument,
        timeframe=timeframe,
        start=start,
        end=end,
    )
    return ingest_candles(
        instrument=instrument,
        timeframe=timeframe,
        records=records,
        corporate_actions=corporate_actions,
        apply_adjustments=apply_adjustments,
        source=adapter_source(adapter) if source is None else source,
    )


class CandleCSVAdapter:
    """Read candles from CSV text with a header row.

    Columns: ``timestamp,open,high,low,close,volume``. ``volume`` is optional.
    ``timestamp`` must be ISO 8601. A value without a timezone offset is read
    as UTC. ``start`` and ``end`` must be timezone-aware.

    Rows with unreadable numbers or timestamps raise ``ValueError`` with the
    line number.
    """

    COLUMNS = ("timestamp", "open", "high", "low", "close")
    OPTIONAL_COLUMNS = ("volume",)
    provider_name = "csv"

    def __init__(self, csv_text: str, *, delimiter: str = ","):
        self.csv_text = csv_text
        self.delimiter = delimiter

    def fetch_candles(
        self,
        *,
        instrument: Instrument,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[CandleRecord]:
        if timeframe not in Candle.Timeframe.values:
            raise ValueError(f"Unknown timeframe: {timeframe!r}")
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        start_utc = start.astimezone(dt_timezone.utc)
        end_utc = end.astimezone(dt_timezone.utc)
        if end_utc < start_utc:
            raise ValueError("end must not be before start")
        by_timestamp: dict[datetime, CandleRecord] = {}
        reader = csv.DictReader(io.StringIO(self.csv_text), delimiter=self.delimiter)
        header = reader.fieldnames or []
        missing = [name for name in self.COLUMNS if name not in header]
        if missing:
            raise ValueError(f"CSV is missing required columns: {', '.join(missing)}")

        for line_number, row in enumerate(reader, start=2):
            try:
                timestamp = self._parse_timestamp(row["timestamp"])
                values = {name: Decimal((row[name] or "").strip()) for name in self.COLUMNS[1:]}
                volume = Decimal((row.get("volume") or "0").strip() or "0")
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"CSV line {line_number}: {exc}") from exc

            timestamp = timestamp.astimezone(dt_timezone.utc)
            # The adapter returns rows in the requested window. Rows outside it
            # are dropped here; invalid values stay in the list for reporting.
            if timestamp < start_utc or timestamp > end_utc:
                continue
            # One record per timestamp (the last row wins) in ascending order,
            # whatever order the file has.
            by_timestamp[timestamp] = CandleRecord(
                timestamp=timestamp,
                volume=volume,
                **values,
            )
        return [by_timestamp[ts] for ts in sorted(by_timestamp)]

    @staticmethod
    def _parse_timestamp(raw: str) -> datetime:
        raw = (raw or "").strip()
        if not raw:
            raise ValueError("timestamp is empty")
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt_timezone.utc)
        return value
