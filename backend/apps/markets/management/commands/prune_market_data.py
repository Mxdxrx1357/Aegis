"""Prune market candles older than a retention window."""

from django.core.management.base import BaseCommand
from datetime import timedelta

from django.utils import timezone

from apps.markets.models import Candle


class Command(BaseCommand):
    help = "Delete market candles older than the given number of days."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=365,
            help="Retention window in days (default 365).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report how many rows would be deleted without deleting.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        cutoff = timezone.now() - timedelta(days=days)
        queryset = Candle.objects.filter(timestamp__lt=cutoff)
        count = queryset.count()
        if options["dry_run"]:
            self.stdout.write(
                self.style.WARNING(f"Would delete {count} candle(s) older than {days} days.")
            )
            return
        deleted, _ = queryset.delete()
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} candle(s)."))