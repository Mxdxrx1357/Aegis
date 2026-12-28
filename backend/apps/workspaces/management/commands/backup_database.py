"""Dump the database to a JSON file for backup/restore drills."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import connections


class Command(BaseCommand):
    help = "Write a JSON dump of all application data to a backup file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            dest="output",
            default=None,
            help="Destination file path (default: backups/aegis-<timestamp>.json).",
        )
        parser.add_argument(
            "--indent",
            type=int,
            default=2,
            help="JSON indentation (default: 2).",
        )

    def handle(self, *args, **options):
        output = options["output"]
        if output is None:
            base = Path(getattr(settings, "BASE_DIR", ".")) / "backups"
            base.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            output = str(base / f"aegis-{stamp}.json")
        destination = Path(output)
        partial_path = None
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Use Django's serializer so the dump is portable across DB engines.
            objects = []
            for model in self._models():
                objects.extend(model.objects.all())
            # Write to a temporary file next to the destination and move it into
            # place only after the whole dump is on disk. A failed write (for
            # example a full disk) must not leave a truncated file under the
            # final name or destroy an older backup stored at that path.
            descriptor, partial_name = tempfile.mkstemp(
                prefix=f".{destination.name}.",
                suffix=".partial",
                dir=str(destination.parent),
            )
            partial_path = Path(partial_name)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                serializers.serialize(
                    "json", objects, stream=handle, indent=options["indent"]
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(partial_path, destination)
            partial_path = None
        except OSError as exc:
            raise CommandError(f"Could not write backup to {destination}: {exc}")
        finally:
            if partial_path is not None:
                try:
                    partial_path.unlink()
                except OSError:
                    pass
        self.stdout.write(self.style.SUCCESS(f"Backup written to {output}"))

    def _models(self):
        from django.apps import apps

        models = []
        for app_config in apps.get_app_configs():
            if app_config.name.startswith("django."):
                continue
            for model in app_config.get_models():
                models.append(model)
        return models
