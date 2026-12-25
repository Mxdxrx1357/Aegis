"""Verify a backup file is readable and contains application data."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Validate a backup JSON file produced by backup_database."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to the backup JSON file.")
        parser.add_argument(
            "--min-objects",
            type=int,
            default=1,
            help="Minimum number of objects the backup must contain.",
        )

    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.is_file():
            self.stderr.write(self.style.ERROR(f"Backup file not found: {path}"))
            raise SystemExit(1)
        try:
            with path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            self.stderr.write(self.style.ERROR(f"Backup is not valid JSON: {exc}"))
            raise SystemExit(1)
        if not isinstance(data, list):
            self.stderr.write(self.style.ERROR("Backup must be a JSON list."))
            raise SystemExit(1)
        if len(data) < options["min_objects"]:
            self.stderr.write(
                self.style.ERROR(
                    f"Backup has {len(data)} objects; expected at least "
                    f"{options['min_objects']}."
                )
            )
            raise SystemExit(1)
        self.stdout.write(
            self.style.SUCCESS(f"Backup valid: {len(data)} objects in {path}")
        )