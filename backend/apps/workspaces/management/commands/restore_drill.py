"""Run a backup and restore drill without touching the live database."""

from django.core.management.base import BaseCommand

from apps.workspaces.services import run_backup_restore_drill


class Command(BaseCommand):
    help = "Create a backup, deserialize it, and report the restore drill result."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            dest="output",
            default=None,
            help="Optional path to keep the drill backup.",
        )

    def handle(self, *args, **options):
        result = run_backup_restore_drill(destination=options.get("output"))
        self.stdout.write(
            self.style.SUCCESS(
                f"Restore drill OK: {result['objects']} objects in {result['backup']}"
            )
        )
