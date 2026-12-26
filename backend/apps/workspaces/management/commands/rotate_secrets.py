"""Re-encrypt stored workspace secrets with the active encryption key."""

from django.core.management.base import BaseCommand

from apps.workspaces.models import Workspace
from apps.workspaces.services import rotate_workspace_secrets


class Command(BaseCommand):
    help = "Re-encrypt workspace secrets (SSO, broker credentials) with the active key."

    def handle(self, *args, **options):
        total_rotated = 0
        total_failed = 0
        for workspace in Workspace.objects.all():
            result = rotate_workspace_secrets(workspace=workspace)
            total_rotated += result.get("rotated", 0)
            total_failed += result.get("failed", 0)
        self.stdout.write(
            self.style.SUCCESS(
                f"Rotated {total_rotated} secret(s). {total_failed} failed."
            )
        )
