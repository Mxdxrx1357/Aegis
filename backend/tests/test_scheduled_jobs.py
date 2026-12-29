"""Scheduled job ledger tests: leases, retries, crash recovery and dead letters."""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.jobs import (
    acknowledge_scheduled_job_dead_letter,
    check_scheduled_job_dead_letters,
    heartbeat_scheduled_job,
    maintain_scheduled_jobs,
    recover_stale_scheduled_jobs,
    run_scheduled_job,
    scheduled_job,
    scheduled_job_health,
)
from apps.workspaces.models import Alert, AuditLog, Membership, ScheduledJobRun
from apps.workspaces.services import create_workspace, service_health
from apps.workspaces.tasks import maintain_scheduled_jobs as maintain_task
from apps.workspaces.tasks import record_celery_heartbeat

RUNNING = ScheduledJobRun.Status.RUNNING
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED
FAILED = ScheduledJobRun.Status.FAILED
ABANDONED = ScheduledJobRun.Status.ABANDONED
DEAD_LETTER = ScheduledJobRun.Status.DEAD_LETTER
ACKNOWLEDGED = ScheduledJobRun.Status.ACKNOWLEDGED


def make_run(name="demo.job", *, status_value=RUNNING, attempt=1, now=None, lease=300, **extra):
    now = now or timezone.now()
    values = {
        "name": name,
        "status": status_value,
        "attempt": attempt,
        "started_at": now,
        "heartbeat_at": now,
        "lease_expires_at": now + timedelta(seconds=lease),
    }
    values.update(extra)
    return ScheduledJobRun.objects.create(**values)


class ScheduledJobModelTests(TestCase):
    def test_one_running_row_per_job_name(self):
        make_run("demo.job")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_run("demo.job")
        # Other jobs and finished rows may repeat.
        make_run("other.job")
        make_run("demo.job", status_value=SUCCEEDED, finished_at=timezone.now())
        make_run("demo.job", status_value=SUCCEEDED, finished_at=timezone.now())

    def test_invalid_status_and_attempt_are_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_run("bad.status", status_value="mystery")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_run("bad.attempt", attempt=0)


class ScheduledJobRunnerTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def test_successful_run_records_result_and_returns_value(self):
        result = run_scheduled_job("demo.success", lambda: {"checked": 3}, now=self.now)
        self.assertEqual(result, {"checked": 3})
        run = ScheduledJobRun.objects.get(name="demo.success")
        self.assertEqual(run.status, SUCCEEDED)
        self.assertEqual(run.attempt, 1)
        self.assertEqual(run.result, {"value": {"checked": 3}})
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(run.started_at, self.now)
        self.assertEqual(run.lease_expires_at, self.now + timedelta(seconds=300))

    def test_unserialisable_result_is_stored_as_text(self):
        from decimal import Decimal

        result = run_scheduled_job("demo.decimal", lambda: Decimal("1.5"), now=self.now)
        self.assertEqual(result, Decimal("1.5"))
        run = ScheduledJobRun.objects.get(name="demo.decimal")
        self.assertEqual(run.result, {"value": "1.5"})

    def test_failure_records_attempt_and_waits_for_backoff(self):
        calls = []

        def failing():
            calls.append(1)
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            run_scheduled_job("demo.fail", failing, now=self.now, max_attempts=3)
        first = ScheduledJobRun.objects.get(name="demo.fail")
        self.assertEqual(first.status, FAILED)
        self.assertEqual(first.attempt, 1)
        self.assertIn("RuntimeError: boom", first.error)
        self.assertIsNotNone(first.next_retry_at)
        self.assertEqual(first.next_retry_at, first.finished_at + timedelta(seconds=60))

        # A tick inside the backoff window skips the job.
        skipped = run_scheduled_job(
            "demo.fail", failing, now=first.finished_at + timedelta(seconds=10), max_attempts=3
        )
        self.assertIsNone(skipped)
        self.assertEqual(len(calls), 1)

        # After the backoff the next attempt runs and succeeds.
        later = first.finished_at + timedelta(seconds=61)
        self.assertEqual(run_scheduled_job("demo.fail", lambda: 7, now=later), 7)
        second = (
            ScheduledJobRun.objects.filter(name="demo.fail").order_by("-started_at").first()
        )
        self.assertEqual(second.status, SUCCEEDED)
        self.assertEqual(second.attempt, 2)

    @override_settings(SCHEDULED_JOB_MAX_ATTEMPTS=2)
    def test_dead_letter_after_max_attempts_then_acknowledge(self):
        user = User.objects.create_user(email="ops@example.com")
        workspace = create_workspace(name="Ops", owner=user)
        calls = []

        def failing():
            calls.append(1)
            raise ValueError("still broken")

        with self.assertRaises(ValueError):
            run_scheduled_job("demo.dead", failing, now=self.now)
        with self.assertRaises(ValueError):
            run_scheduled_job("demo.dead", failing, now=self.now + timedelta(hours=1))
        latest = ScheduledJobRun.objects.filter(name="demo.dead").order_by("-started_at").first()
        self.assertEqual(latest.status, DEAD_LETTER)
        self.assertEqual(latest.attempt, 2)
        self.assertIsNone(latest.next_retry_at)

        # Further ticks skip the dead-lettered job.
        self.assertIsNone(
            run_scheduled_job("demo.dead", failing, now=self.now + timedelta(hours=5))
        )
        self.assertEqual(len(calls), 2)

        self.assertEqual(check_scheduled_job_dead_letters(now=timezone.now()), 1)
        alert = Alert.objects.get(
            workspace=workspace,
            kind=Alert.Kind.SERVICE_HEALTH,
            source_type="scheduled_job",
            source_id="demo.dead",
            is_resolved=False,
        )
        self.assertIn("still broken", alert.detail)
        health = service_health(now=timezone.now())
        self.assertEqual(health["dead_letter_jobs"], 1)
        self.assertEqual(health["jobs_status"], "error")

        cleared = acknowledge_scheduled_job_dead_letter(
            "demo.dead", actor=user, workspace=workspace, now=timezone.now()
        )
        self.assertEqual(cleared, 1)
        self.assertFalse(
            Alert.objects.filter(workspace=workspace, source_id="demo.dead", is_resolved=False).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=workspace,
                action="scheduled_job.dead_letter_acknowledged",
                actor=user,
                target_id="demo.dead",
            ).exists()
        )
        self.assertTrue(
            ScheduledJobRun.objects.filter(name="demo.dead", status=ACKNOWLEDGED).exists()
        )
        health = service_health(now=timezone.now())
        self.assertEqual(health["dead_letter_jobs"], 0)
        self.assertEqual(health["jobs_status"], "ok")

        # The next tick runs the job again with a fresh attempt count.
        self.assertEqual(
            run_scheduled_job(
                "demo.dead", lambda: "ok", now=self.now + timedelta(hours=6)
            ),
            "ok",
        )
        fresh = ScheduledJobRun.objects.filter(name="demo.dead").order_by("-started_at").first()
        self.assertEqual(fresh.status, SUCCEEDED)
        self.assertEqual(fresh.attempt, 1)

    def test_live_lease_blocks_second_worker(self):
        make_run("demo.locked", now=self.now, lease=300)
        calls = []
        result = run_scheduled_job("demo.locked", lambda: calls.append(1), now=self.now + timedelta(seconds=10))
        self.assertIsNone(result)
        self.assertEqual(calls, [])

    def test_expired_lease_is_abandoned_and_retried(self):
        make_run("demo.crash", now=self.now, lease=60)
        calls = []
        result = run_scheduled_job(
            "demo.crash", lambda: calls.append(1) or 5, now=self.now + timedelta(seconds=61)
        )
        self.assertEqual(result, 5)
        self.assertEqual(len(calls), 1)
        rows = list(ScheduledJobRun.objects.filter(name="demo.crash").order_by("started_at"))
        self.assertEqual([row.status for row in rows], [ABANDONED, SUCCEEDED])
        self.assertEqual(rows[0].error, "Lease expired before the job finished.")
        # Crash recovery retries on the next tick instead of waiting for backoff.
        self.assertIsNone(rows[0].next_retry_at)
        self.assertEqual(rows[1].attempt, 2)

    @override_settings(SCHEDULED_JOB_MAX_ATTEMPTS=1)
    def test_abandoned_last_attempt_becomes_dead_letter(self):
        make_run("demo.crash", now=self.now, lease=60)
        calls = []
        result = run_scheduled_job(
            "demo.crash", lambda: calls.append(1), now=self.now + timedelta(seconds=61)
        )
        self.assertIsNone(result)
        self.assertEqual(calls, [])
        rows = list(ScheduledJobRun.objects.filter(name="demo.crash").order_by("started_at"))
        self.assertEqual([row.status for row in rows], [ABANDONED, DEAD_LETTER])
        self.assertEqual(rows[1].attempt, 2)

    def test_recover_stale_only_touches_expired_running_rows(self):
        make_run("demo.old", now=self.now, lease=30)
        make_run("demo.live", now=self.now, lease=300)
        make_run("demo.done", status_value=SUCCEEDED, now=self.now, lease=30)
        recovered = recover_stale_scheduled_jobs(now=self.now + timedelta(seconds=60))
        self.assertEqual(recovered, 1)
        self.assertEqual(
            ScheduledJobRun.objects.get(name="demo.old").status, ABANDONED
        )
        self.assertEqual(
            ScheduledJobRun.objects.get(name="demo.live").status, RUNNING
        )
        self.assertEqual(
            ScheduledJobRun.objects.get(name="demo.done").status, SUCCEEDED
        )

    def test_heartbeat_extends_lease(self):
        make_run("demo.beat", now=self.now, lease=30)
        beat_at = self.now + timedelta(seconds=20)
        self.assertTrue(heartbeat_scheduled_job("demo.beat", now=beat_at))
        row = ScheduledJobRun.objects.get(name="demo.beat")
        self.assertEqual(row.heartbeat_at, beat_at)
        self.assertEqual(row.lease_expires_at, beat_at + timedelta(seconds=300))
        self.assertFalse(heartbeat_scheduled_job("demo.missing", now=beat_at))

    def test_decorator_records_run_named_after_function(self):
        @scheduled_job
        def sample_job():
            return 11

        @scheduled_job(name="demo.explicit", max_attempts=1)
        def other_job():
            return 12

        self.assertEqual(sample_job(), 11)
        self.assertEqual(other_job(), 12)
        self.assertTrue(
            ScheduledJobRun.objects.filter(
                name=f"{sample_job.__module__}.{sample_job.__qualname__}",
                status=SUCCEEDED,
            ).exists()
        )
        self.assertEqual(
            ScheduledJobRun.objects.get(name="demo.explicit").result, {"value": 12}
        )

    def test_wrapped_celery_task_is_recorded_and_sweep_task_runs(self):
        self.assertEqual(record_celery_heartbeat(), "ok")
        run = ScheduledJobRun.objects.get(
            name="apps.workspaces.tasks.record_celery_heartbeat"
        )
        self.assertEqual(run.status, SUCCEEDED)
        summary = maintain_task()
        self.assertEqual(summary, {"recovered": 0, "dead_letter": 0, "overdue": 0})
        self.assertEqual(
            maintain_scheduled_jobs(),
            {"recovered": 0, "dead_letter": 0, "overdue": 0},
        )

    def test_health_lists_latest_runs_and_stale_flag(self):
        make_run("demo.stale", now=self.now, lease=10)
        make_run("demo.ok", status_value=SUCCEEDED, now=self.now, finished_at=self.now)
        health = {job["name"]: job for job in scheduled_job_health(now=self.now + timedelta(seconds=60))}
        self.assertTrue(health["demo.stale"]["stale"])
        self.assertEqual(health["demo.stale"]["status"], RUNNING)
        self.assertFalse(health["demo.ok"]["stale"])
        self.assertEqual(len(health["demo.ok"]["recent_runs"]), 1)
        self.assertIn("lease_expires_at", health["demo.ok"])


class ScheduledJobApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Ops", owner=self.owner)
        self.client = APIClient()
        self.now = timezone.now()

    def make_dead_letter(self, name="demo.api"):
        make_run(name, status_value=DEAD_LETTER, now=self.now, finished_at=self.now, error="ValueError: x")
        check_scheduled_job_dead_letters(now=self.now)

    def test_system_health_includes_jobs(self):
        self.make_dead_letter()
        self.client.force_authenticate(user=self.owner)
        url = reverse(
            "workspace-system-health", kwargs={"workspace_id": self.workspace.id}
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["dead_letter_jobs"], 1)
        names = {job["name"] for job in response.data["jobs"]}
        self.assertIn("demo.api", names)
        dead = [job for job in response.data["jobs"] if job["name"] == "demo.api"][0]
        self.assertEqual(dead["status"], DEAD_LETTER)

    def test_acknowledge_requires_admin_and_known_job(self):
        self.make_dead_letter()
        url = reverse(
            "workspace-scheduled-job-acknowledge",
            kwargs={"workspace_id": self.workspace.id, "job_name": "demo.api"},
        )
        outsider = User.objects.create_user(email="outsider@example.com")
        self.client.force_authenticate(user=outsider)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_404_NOT_FOUND)

        member = User.objects.create_user(email="member@example.com")
        Membership.objects.create(workspace=self.workspace, user=member, role=Membership.Role.MEMBER)
        self.client.force_authenticate(user=member)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)

        admin = User.objects.create_user(email="admin@example.com")
        Membership.objects.create(workspace=self.workspace, user=admin, role=Membership.Role.ADMIN)
        self.client.force_authenticate(user=admin)
        unknown = reverse(
            "workspace-scheduled-job-acknowledge",
            kwargs={"workspace_id": self.workspace.id, "job_name": "no.such.job"},
        )
        self.assertEqual(self.client.post(unknown).status_code, status.HTTP_404_NOT_FOUND)

        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"job": "demo.api", "cleared": 1})
        self.assertFalse(
            Alert.objects.filter(
                workspace=self.workspace, source_id="demo.api", is_resolved=False
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace,
                action="scheduled_job.dead_letter_acknowledged",
                actor=admin,
                target_id="demo.api",
            ).exists()
        )
