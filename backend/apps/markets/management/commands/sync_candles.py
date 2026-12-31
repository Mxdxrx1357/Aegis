"""Fetch real candle history from the configured market data providers."""

from django.core.management.base import BaseCommand, CommandError

from apps.markets.live import fetch_candle_history
from apps.markets.models import Instrument

DEFAULT_TIMEFRAMES = ["5m", "15m", "1h", "4h", "1d"]


class Command(BaseCommand):
    help = (
        "Download recent closed candles from the configured market data "
        "providers (Binance for crypto, Yahoo Finance or Stooq for equities) "
        "and store them. This is the command to run once on a new environment "
        "or after switching an instrument to real market data; the chart then "
        "keeps the newest bars up to date on its own."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--instrument",
            action="append",
            default=[],
            metavar="SYMBOL",
            help=(
                "Symbol (BTCUSDT) or EXCHANGE:SYMBOL (BINANCE:BTCUSDT). "
                "Repeatable. Defaults to every active instrument."
            ),
        )
        parser.add_argument(
            "--timeframe",
            action="append",
            default=[],
            help=(
                "Timeframe to fetch, repeatable. Defaults to "
                + ", ".join(DEFAULT_TIMEFRAMES)
                + "."
            ),
        )
        parser.add_argument(
            "--bars",
            type=int,
            default=500,
            help="Closed bars to keep per instrument and timeframe (default 500).",
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help=(
                "Delete stored candles for each instrument and timeframe that "
                "are not part of the fetched history, for example old demo "
                "candles."
            ),
        )

    def handle(self, *args, **options):
        instruments = self._instruments(options["instrument"])
        timeframes = options["timeframe"] or DEFAULT_TIMEFRAMES
        bars = options["bars"]
        if bars < 1:
            raise CommandError("--bars must be at least 1.")

        failures = []
        for instrument in instruments:
            for timeframe in timeframes:
                try:
                    result = fetch_candle_history(
                        instrument,
                        timeframe,
                        bars=bars,
                        replace=options["replace"],
                    )
                except Exception as exc:  # report every series, then fail once
                    failures.append(f"{instrument.symbol} {timeframe}: {exc}")
                    self.stderr.write(
                        self.style.ERROR(
                            f"{instrument.exchange}:{instrument.symbol} {timeframe}: {exc}"
                        )
                    )
                    continue
                self.stdout.write(
                    self.style.SUCCESS(
                        f"{instrument.exchange}:{instrument.symbol} {timeframe}: "
                        f"{result.inserted} new, {result.updated} updated, "
                        f"{len(result.rejected)} rejected"
                    )
                )
        if failures:
            raise CommandError(
                "Some series could not be synced:\n" + "\n".join(failures)
            )

    @staticmethod
    def _instruments(selectors):
        queryset = Instrument.objects.filter(is_active=True)
        if not selectors:
            return list(queryset.order_by("exchange", "symbol"))
        chosen = []
        for raw in selectors:
            value = str(raw or "").strip()
            if ":" in value:
                exchange, _, symbol = value.partition(":")
                rows = queryset.filter(exchange__iexact=exchange.strip(), symbol__iexact=symbol.strip())
            else:
                rows = queryset.filter(symbol__iexact=value)
            matches = list(rows)
            if not matches:
                raise CommandError(f"Unknown or inactive instrument: {raw}")
            for match in matches:
                if match not in chosen:
                    chosen.append(match)
        return chosen
