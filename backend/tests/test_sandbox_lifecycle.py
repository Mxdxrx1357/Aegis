"""Tests for sandbox run lifecycle recovery and its scheduled task (ADR 0052)."""

from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.observability.metrics import render_metrics
from apps.strategies.lifecycle import (
    STALE_RUN_ERROR,
    clear_expired_slots,
    expire_stale_runs,
    reap_stale_sandbox_runs,
)
from apps.strategies.models import SandboxRunRecord, SandboxSlot
from apps.strategies.runner import FakeStrategyRunner, build_request
from apps.strategies.runner_service import execute_sandbox_run
from apps.strategies.services import add_strategy_version, create_strategy
from apps.strategies.tasks import reap_stale_sandbox_runs as reap_task
from apps.workspaces.models import AuditLog
from apps.workspaces.services import create_workspace


@override_settings(SANDBOX_RUNNER_STALE_AFTER_SECONDS=120)
class SandboxLifecycleTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="return [0]")
        self.now = timezone.now()

    def record(
        self,
        *,
        status=SandboxRunRecord.Status.RUNNING,
        age_seconds=600,
        workspace=None,
        trigger="paper",
        version=None,
    ):
        started_at = self.now - timedelta(seconds=age_seconds)
        finished_at = None
        if status != SandboxRunRecord.Status.RUNNING:
            finished_at = started_at + timedelta(seconds=1)
        return SandboxRunRecord.objects.create(
            workspace=workspace or self.workspace,
            strategy_version=version,
            trigger=trigger,
            status=status,
            error="",
            started_at=started_at,
            finished_at=finished_at,
        )

    def slot(self, *, expires_in=60, workspace=None):
        return SandboxSlot.objects.create(
            workspace=workspace or self.workspace,
            expires_at=self.now + timedelta(seconds=expires_in),
        )

    def test_expire_stale_runs_fails_only_stale_running_records(self):
        stale = self.record(age_seconds=600, version=self.version)
        fresh = self.record(age_seconds=10)
        old_succeeded = self.record(
            status=SandboxRunRecord.Status.SUCCEEDED, age_seconds=600
        )

        expired = expire_stale_runs(now=self.now)

        self.assertEqual(expired, 1)
        stale.refresh_from_db()
        self.assertEqual(stale.status, SandboxRunRecord.Status.FAILED)
        self.assertEqual(stale.error, STALE_RUN_ERROR)
        self.assertEqual(stale.finished_at, self.now)
        fresh.refresh_from_db()
        self.assertEqual(fresh.status, SandboxRunRecord.Status.RUNNING)
        old_succeeded.refresh_from_db()
        self.assertEqual(old_succeeded.status, SandboxRunRecord.Status.SUCCEEDED)
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="sandbox_run.failed"
        )
        self.assertEqual(audit.target_type, "sandbox_run")
        self.assertEqual(audit.target_id, str(stale.id))
        self.assertIs(audit.metadata["expired"], True)
        self.assertEqual(audit.metadata["status"], "failed")
        self.assertEqual(audit.metadata["trigger"], "paper")
        self.assertEqual(audit.metadata["strategy_version_id"], str(self.version.pk))

    def test_expire_stale_runs_can_be_scoped_to_one_workspace(self):
        other_owner = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_owner)
        mine = self.record(age_seconds=600)
        theirs = self.record(age_seconds=600, workspace=other_workspace)

        expired = expire_stale_runs(now=self.now, workspace=self.workspace)

        self.assertEqual(expired, 1)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual(mine.status, SandboxRunRecord.Status.FAILED)
        self.assertEqual(theirs.status, SandboxRunRecord.Status.RUNNING)

        self.assertEqual(expire_stale_runs(now=self.now), 1)
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, SandboxRunRecord.Status.FAILED)

    def test_expire_stale_runs_is_idempotent(self):
        self.record(age_seconds=600)

        self.assertEqual(expire_stale_runs(now=self.now), 1)
        self.assertEqual(expire_stale_runs(now=self.now), 0)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="sandbox_run.failed"
            ).count(),
            1,
        )

    def test_clear_expired_slots_removes_only_expired_rows(self):
        expired_a = self.slot(expires_in=-5)
        expired_b = self.slot(expires_in=0)
        active = self.slot(expires_in=60)

        removed = clear_expired_slots(now=self.now)

        self.assertEqual(removed, 2)
        remaining = list(SandboxSlot.objects.values_list("id", flat=True))
        self.assertEqual(remaining, [active.id])
        self.assertNotIn(expired_a.id, remaining)
        self.assertNotIn(expired_b.id, remaining)

    def test_reap_reports_counts_logs_and_is_idempotent(self):
        other_owner = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_owner)
        self.record(age_seconds=600)
        self.slot(expires_in=-5)
        self.slot(expires_in=-10, workspace=other_workspace)
        self.slot(expires_in=60)

        with self.assertLogs("apps.strategies.lifecycle", level="INFO") as logs:
            summary = reap_stale_sandbox_runs(now=self.now)

        self.assertEqual(summary, {"expired_runs": 1, "expired_slots": 2})
        self.assertIn("Reaped 1 stale sandbox run(s) and 2 expired sandbox slot(s)", "\n".join(logs.output))
        self.assertEqual(SandboxSlot.objects.count(), 1)
        self.assertEqual(
            reap_stale_sandbox_runs(now=self.now),
            {"expired_runs": 0, "expired_slots": 0},
        )

    def test_reaped_runs_update_metrics(self):
        self.record(age_seconds=600)
        self.assertIn("aegis_sandbox_runs_running 1", render_metrics())

        reap_stale_sandbox_runs(now=self.now)

        text = render_metrics()
        self.assertIn("aegis_sandbox_runs_running 0", text)
        self.assertIn('aegis_sandbox_runs_24h{status="failed"} 1', text)
        self.assertIn('aegis_sandbox_runs_24h{status="succeeded"} 0', text)

    def test_reap_task_calls_service_and_is_scheduled(self):
        entry = settings.CELERY_BEAT_SCHEDULE["reap-stale-sandbox-runs"]
        self.assertEqual(
            entry["task"], "apps.strategies.tasks.reap_stale_sandbox_runs"
        )
        self.assertLessEqual(float(entry["schedule"]), 60.0)

        with patch(
            "apps.strategies.tasks.reap_stale_sandbox_runs_service",
            return_value={"expired_runs": 2, "expired_slots": 3},
        ) as service:
            result = reap_task()

        service.assert_called_once_with()
        self.assertEqual(result, {"expired_runs": 2, "expired_slots": 3})

    def test_runner_service_expires_stale_runs_with_shared_helper(self):
        stale = self.record(age_seconds=600, version=self.version)
        request = build_request(
            code="x = 1\n",
            prices=[100, 101],
            parameters={},
            workspace_id=str(self.workspace.id),
            strategy_version_id=str(self.version.pk),
            trigger="paper",
        )

        result = execute_sandbox_run(
            workspace_id=self.workspace.id,
            request=request,
            runner=FakeStrategyRunner(signals=[1, 0]),
        )

        self.assertEqual(result.signals, [1, 0])
        stale.refresh_from_db()
        self.assertEqual(stale.status, SandboxRunRecord.Status.FAILED)
        self.assertEqual(stale.error, STALE_RUN_ERROR)
        self.assertIsNotNone(stale.finished_at)
        expired_audit = AuditLog.objects.get(
            workspace=self.workspace,
            action="sandbox_run.failed",
            target_id=str(stale.id),
        )
        self.assertIs(expired_audit.metadata["expired"], True)
