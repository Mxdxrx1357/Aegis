"""Prune audit logs older than the configured retention window."""

from django.core.management.base import BaseCommand

from apps.workspaces.services import cleanup_old_audit_logs


class Command(BaseCommand):
    help = "Delete audit logs older than AUDIT_LOG_RETENTION_DAYS."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Override the retention window in days.",
        )

    def handle(self, *args, **options):
        deleted = cleanup_old_audit_logs(retention_days=options["days"])
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} audit log(s)."))