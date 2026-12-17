"""Per-workspace limit on concurrent strategy sandbox runs.

A slot row is created for each active run and deleted when the run ends.
Stale slots expire so a crashed worker cannot block a workspace forever.
"""

from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.workspaces.models import Workspace

from .models import SandboxSlot
from .runner import SANDBOX_CONCURRENCY_MESSAGE, StrategyConcurrencyError


@contextmanager
def sandbox_run_slot(workspace_id):
    """Reserve a sandbox slot for ``workspace_id`` or raise the limit error."""
    limit = settings.SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE
    if not workspace_id or limit <= 0:
        yield
        return
    now = timezone.now()
    with transaction.atomic():
        # Lock the workspace row so two workers cannot both take the last slot.
        try:
            Workspace.objects.select_for_update().get(pk=workspace_id)
        except Workspace.DoesNotExist:
            raise StrategyConcurrencyError("Workspace not found.") from None
        SandboxSlot.objects.filter(workspace_id=workspace_id, expires_at__lte=now).delete()
        active = SandboxSlot.objects.filter(workspace_id=workspace_id).count()
        if active >= limit:
            raise StrategyConcurrencyError(SANDBOX_CONCURRENCY_MESSAGE)
        slot = SandboxSlot.objects.create(
            workspace_id=workspace_id,
            expires_at=now + timedelta(seconds=settings.SANDBOX_SLOT_TTL_SECONDS),
        )
    try:
        yield
    finally:
        SandboxSlot.objects.filter(pk=slot.pk).delete()
