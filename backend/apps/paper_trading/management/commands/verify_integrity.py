"""Verify stored paper trading data against orders, fills and the ledger."""

import json
import uuid

from django.core.management.base import BaseCommand, CommandError

from apps.paper_trading.integrity import verify_paper_accounts
from apps.paper_trading.models import PaperAccount
from apps.workspaces.models import Workspace


def _parse_uuid(value: str | None, label: str) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        raise CommandError(f"--{label} must be a UUID: {value}")


class Command(BaseCommand):
    help = (
        "Reconcile every paper account and report accounts whose stored data "
        "disagrees with their orders, fills or cash ledger."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--workspace",
            default=None,
            help="Limit the check to one workspace UUID.",
        )
        parser.add_argument(
            "--account",
            default=None,
            help="Limit the check to one paper account UUID.",
        )
        parser.add_argument(
            "--json",
            dest="as_json",
            action="store_true",
            help="Print the full report as JSON.",
        )

    def handle(self, *args, **options):
        workspace_id = _parse_uuid(options.get("workspace"), "workspace")
        account_id = _parse_uuid(options.get("account"), "account")
        if workspace_id is not None and not Workspace.objects.filter(
            pk=workspace_id
        ).exists():
            raise CommandError(f"Workspace not found: {workspace_id}")
        if account_id is not None:
            account = PaperAccount.objects.filter(pk=account_id).first()
            if account is None:
                raise CommandError(f"Paper account not found: {account_id}")
            if workspace_id is not None and account.workspace_id != workspace_id:
                raise CommandError(
                    f"Paper account {account_id} is not in workspace {workspace_id}."
                )

        report = verify_paper_accounts(workspace=workspace_id, account=account_id)

        if options.get("as_json"):
            self.stdout.write(json.dumps(report, indent=2))
        else:
            for entry in report["accounts"]:
                if entry["ok"]:
                    continue
                issues = ", ".join(entry["issues"]) or "unknown"
                self.stdout.write(
                    f"Paper account {entry['account_id']} ({entry['name']}, "
                    f"workspace {entry['workspace_id']}): {issues}"
                )
            summary = (
                f"Checked {report['checked']} paper account(s): "
                f"{report['clean']} clean, {report['with_issues']} with issues."
            )
            if report["ok"]:
                self.stdout.write(self.style.SUCCESS(summary))
            else:
                self.stdout.write(self.style.ERROR(summary))

        if not report["ok"]:
            raise SystemExit(1)
