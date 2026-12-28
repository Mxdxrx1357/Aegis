"""Replay stored candles deterministically from the command line."""

import json
import uuid
from datetime import datetime, timezone as dt_timezone

from django.core.management.base import BaseCommand, CommandError

from apps.markets.models import Candle, Instrument
from apps.markets.replay import ReplayError, canonical_json, replay_candles


def _parse_datetime(raw: str, name: str) -> datetime:
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise CommandError(
            f"Invalid --{name} value {raw!r}. Use ISO-8601, for example 2025-01-01T00:00:00Z."
        ) from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_timezone.utc)
    return value


def _resolve_instrument(raw: str) -> Instrument:
    text = raw.strip()
    try:
        instrument_id = uuid.UUID(text)
    except ValueError:
        instrument_id = None
    if instrument_id is not None:
        instrument = Instrument.objects.filter(pk=instrument_id).first()
        if instrument is None:
            raise CommandError(f"No instrument with id {instrument_id}.")
        return instrument

    if ":" not in text:
        raise CommandError(
            f"Unknown instrument {raw!r}. Pass a UUID or EXCHANGE:SYMBOL, for example BINANCE:BTCUSDT."
        )
    exchange, symbol = (part.strip() for part in text.split(":", 1))
    if not exchange or not symbol:
        raise CommandError(
            f"Unknown instrument {raw!r}. Pass a UUID or EXCHANGE:SYMBOL, for example BINANCE:BTCUSDT."
        )
    matches = list(
        Instrument.objects.filter(exchange__iexact=exchange, symbol__iexact=symbol)[:2]
    )
    if not matches:
        raise CommandError(f"No instrument matches {exchange}:{symbol}.")
    if len(matches) > 1:
        raise CommandError(
            f"More than one instrument matches {exchange}:{symbol}. Pass the instrument UUID instead."
        )
    return matches[0]


class Command(BaseCommand):
    help = "Replay stored candles in deterministic timestamp order with a SHA-256 digest."

    def add_arguments(self, parser):
        parser.add_argument(
            "--instrument",
            required=True,
            help="Instrument UUID or EXCHANGE:SYMBOL, for example BINANCE:BTCUSDT.",
        )
        parser.add_argument(
            "--timeframe",
            required=True,
            choices=Candle.Timeframe.values,
            help="Candle timeframe, for example 1h or 1d.",
        )
        parser.add_argument(
            "--start",
            help="Inclusive start of the range (ISO-8601, naive values are UTC).",
        )
        parser.add_argument(
            "--end",
            help="Inclusive end of the range (ISO-8601, naive values are UTC).",
        )
        parser.add_argument(
            "--source",
            help="Only replay bars whose stored source matches this label exactly.",
        )
        parser.add_argument(
            "--format",
            choices=("summary", "jsonl"),
            default="summary",
            help="summary prints counts, gaps and digest; jsonl prints one canonical bar per line.",
        )
        parser.add_argument(
            "--fail-on-gaps",
            action="store_true",
            help="Exit with an error after printing when missing bars are detected.",
        )

    def handle(self, *args, **options):
        instrument = _resolve_instrument(options["instrument"])
        start = _parse_datetime(options["start"], "start") if options["start"] else None
        end = _parse_datetime(options["end"], "end") if options["end"] else None
        try:
            result = replay_candles(
                instrument,
                options["timeframe"],
                start=start,
                end=end,
                source=options["source"],
            )
        except ReplayError as exc:
            raise CommandError(str(exc)) from exc

        if options["format"] == "jsonl":
            for bar in result.bars:
                self.stdout.write(canonical_json(bar))
        else:
            self.stdout.write(json.dumps(result.summary(), indent=2, sort_keys=True))

        if options["fail_on_gaps"] and result.missing_bars:
            raise CommandError(
                f"Replay has {result.missing_bars} missing bar(s) across "
                f"{result.gap_count} gap(s)."
            )
