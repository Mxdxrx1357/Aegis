"""Label blank legacy candle sources from the instrument exchange."""

from django.core.management.base import BaseCommand, CommandError

from apps.markets.models import Candle
from apps.markets.provenance import EXCHANGE_SOURCES


class Command(BaseCommand):
    help = (
        "Fill blank candle sources for exchanges with one known writer "
        "(BINANCE, KRAKEN, STOOQ, AEGIS). Rows on other exchanges stay blank."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--exchange",
            help="Only backfill candles for this exchange (case-insensitive).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would change without writing to the database.",
        )

    def handle(self, *args, **options):
        mapping = dict(EXCHANGE_SOURCES)
        only = options.get("exchange")
        if only:
            key = only.strip().upper()
            if key not in mapping:
                known = ", ".join(sorted(mapping))
                raise CommandError(
                    f"Unknown exchange {only!r}. Known exchanges: {known}."
                )
            mapping = {key: mapping[key]}

        dry_run = options["dry_run"]
        total = 0
        for exchange, source in mapping.items():
            queryset = Candle.objects.filter(
                instrument__exchange__iexact=exchange,
                source="",
            )
            if dry_run:
                count = queryset.count()
            else:
                count = queryset.update(source=source)
            total += count
            self.stdout.write(f"{exchange} -> {source}: {count} candle(s)")

        if not only:
            remaining = Candle.objects.filter(source="").count()
            if remaining:
                self.stdout.write(
                    f"Left blank (unknown writer): {remaining} candle(s)"
                )

        verb = "Would update" if dry_run else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} {total} candle(s)."))
