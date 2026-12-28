"""Verify the tamper-evident hash chain of workspace audit entries."""

import json
import uuid

from django.core.management.base import BaseCommand, CommandError

from apps.workspaces.audit_chain import verify_audit_chain
from apps.workspaces.models import Workspace


class Command(BaseCommand):
    help = (
        "Verify every workspace's audit log hash chain and report modified, "
        "missing or unlinked entries."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--workspace",
            default=None,
            help="Limit the check to one workspace UUID.",
        )
        parser.add_argument(
            "--json",
            dest="as_json",
            action="store_true",
            help="Print the full report as JSON.",
        )

    def handle(self, *args, **options):
        workspace_id = None
        raw_workspace = options.get("workspace")
        if raw_workspace is not None:
            try:
                workspace_id = uuid.UUID(str(raw_workspace))
            except (TypeError, ValueError):
                raise CommandError(f"--workspace must be a UUID: {raw_workspace}")
            if not Workspace.objects.filter(pk=workspace_id).exists():
                raise CommandError(f"Workspace not found: {workspace_id}")

        report = verify_audit_chain(workspace=workspace_id)

        if options.get("as_json"):
            self.stdout.write(json.dumps(report, indent=2))
        else:
            for issue in report["issues"]:
                self.stdout.write(
                    f"Workspace {issue['workspace_id']} sequence {issue['sequence']}: "
                    f"{issue['code']} - {issue['detail']}"
                )
            noun = "entry" if report["entries"] == 1 else "entries"
            summary = (
                f"Verified {report['entries']} audit {noun} in "
                f"{report['workspaces']} workspace(s): "
                f"{len(report['issues'])} issue(s)."
            )
            if report["ok"]:
                self.stdout.write(self.style.SUCCESS(summary))
            else:
                self.stdout.write(self.style.ERROR(summary))

        if not report["ok"]:
            raise SystemExit(1)
