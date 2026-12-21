"""Prepare a clean database for browser end-to-end tests."""

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Remove old e2e users and seed the demo workspace for Playwright tests."

    def handle(self, *args, **options):
        deleted, _ = User.objects.filter(email__startswith="e2e-").delete()
        call_command("seed_demo")
        self.stdout.write(self.style.SUCCESS(f"E2E environment ready (removed {deleted} rows)."))
