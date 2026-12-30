"""Export a registered research experiment as an archival bundle."""

import uuid
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.backtesting.experiment_export import (
    bundle_filename,
    bundle_json,
    bundle_runs_csv,
    export_experiment_bundle,
)
from apps.backtesting.experiments import verify_experiment
from apps.backtesting.models import Experiment


class Command(BaseCommand):
    help = (
        "Export one registered experiment as a self-contained JSON bundle "
        "(definition, fingerprints, hashes, metrics, run snapshots and the "
        "latest verification report) or a CSV of its runs."
    )

    def add_arguments(self, parser):
        parser.add_argument("experiment_id", help="Experiment UUID.")
        parser.add_argument(
            "--format",
            choices=["json", "csv"],
            default="json",
            help="Output format (default json).",
        )
        parser.add_argument(
            "--output",
            default="",
            help="Write to this file instead of standard output.",
        )
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Rerun the pinned backtest(s) and embed a fresh verification report.",
        )

    def handle(self, *args, **options):
        try:
            experiment_id = uuid.UUID(str(options["experiment_id"]))
        except (TypeError, ValueError) as exc:
            raise CommandError("experiment_id must be a UUID.") from exc
        experiment = (
            Experiment.objects.select_related("workspace")
            .filter(pk=experiment_id)
            .first()
        )
        if experiment is None:
            raise CommandError(f"Experiment {experiment_id} was not found.")

        verification = None
        if options["verify"]:
            from apps.backtesting.tasks import get_runner

            try:
                verification = verify_experiment(experiment, runner=get_runner())
            except Exception as exc:  # noqa: BLE001
                raise CommandError(f"Could not verify experiment: {exc}") from exc

        bundle = export_experiment_bundle(experiment, verification=verification)
        if options["format"] == "csv":
            payload = bundle_runs_csv(bundle)
            filename = bundle_filename(experiment, "csv")
        else:
            payload = bundle_json(bundle)
            filename = bundle_filename(experiment, "json")

        output = options.get("output") or ""
        if output:
            path = Path(output)
            if path.is_dir():
                path = path / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8", newline="")
            self.stdout.write(
                self.style.SUCCESS(
                    f"Exported experiment {experiment.id} to {path} "
                    f"(checksum {bundle['checksum']})."
                )
            )
        else:
            self.stdout.write(payload)