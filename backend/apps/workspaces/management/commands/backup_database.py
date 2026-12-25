"""Dump the database to a JSON file for backup/restore drills."""

import json
import os
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand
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
            help="JSON indentation level.",
        )

    def handle(self, *args, **options):
        output = options["output"]
        if output is None:
            base = Path(getattr(settings, "BASE_DIR", ".")) / "backups"
            base.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            output = str(base / f"aegis-{stamp}.json")
        Path(output).parent.mkdir(parents=True, exist_ok=True)

        # Use Django's serializer so the dump is portable across DB engines.
        objects = []
        for model in self._models():
            objects.extend(model.objects.all())
        with open(output, "w", encoding="utf-8") as handle:
            serializers.serialize("json", objects, stream=handle, indent=options["indent"])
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