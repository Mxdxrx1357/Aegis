"""Scheduled-job liveness tests: overdue alerts, boundaries and recovery (P1-B).

A job that is in ``CELERY_BEAT_SCHEDULE`` and has run at least once must raise
one ``service_health`` alert per active workspace when its last recorded
activity is older than three times its scheduled interval, unless the latest
attempt is still running with a live lease or the job is dead-lettered (which
has its own alert). The alert resolves automatically when the job runs again.
"""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.workspaces.jobs import (
    OVERDUE_SOURCE_TYPE,
    check_scheduled_job_dead_letters,
    check_scheduled_job_liveness,
    maintain_scheduled_jobs,
)
from apps.workspaces.models import Alert, ScheduledJobRun, Workspace
from apps.workspaces.services import create_workspace

MINUTELY_JOB = "apps.paper_trading.tasks.process_paper_pending_orders"
DAILY_JOB = "apps.paper_trading.tasks.record_paper_equity_snapshots"
RUNNING = ScheduledJobRun.Status.RUNNING
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED
ABANDONED = ScheduledJobRun.Status.ABANDONED
DEAD_LETTER = ScheduledJobRun.Status.DEAD_LETTER


class ScheduledJobLivenessTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.owner = User.objects.create_user(email="liveness@example.com")
        self.workspace = create_workspace(name="Liveness Desk", owner=self.owner)

    def make_run(
        self,
        name,
        *,
        started_ago,
        finished_ago=None,
        heartbeat_ago=None,
        lease_seconds=300,
        status=None,
    ):
        started = self.now - timedelta(seconds=started_ago)
        heartbeat = (
            self.now - timedelta(seconds=heartbeat_ago)
            if heartbeat_ago is not None
            else started
        )
        finished = (
            self.now - timedelta(seconds=finished_ago)
            if finished_ago is not None
            else None
        )
        if status is None:
            status = SUCCEEDED if finished is not None else RUNNING
        return ScheduledJobRun.objects.create(
            name=name,
            status=status,
            attempt=1,
            worker="test",
            started_at=started,
            heartbeat_at=heartbeat,
            lease_expires_at=heartbeat + timedelta(seconds=lease_seconds),
            finished_at=finished,
        )

    def overdue_alerts(self, workspace=None):
        return Alert.objects.filter(
            workspace=workspace or self.workspace,
            source_type=OVERDUE_SOURCE_TYPE,
        )

    def test_overdue_job_raises_one_service_health_alert_per_workspace(self):
        self.make_run(MINUTELY_JOB, started_ago=600, finished_ago=590)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)
        alerts = list(self.overdue_alerts())
        self.assertEqual(len(alerts), 1)
        alert = alerts[0]
        self.assertEqual(alert.kind, Alert.Kind.SERVICE_HEALTH)
        self.assertEqual(alert.severity, Alert.Severity.CRITICAL)
        self.assertEqual(alert.source_id, MINUTELY_JOB)
        self.assertFalse(alert.is_resolved)
        self.assertIn("overdue", alert.summary)
        self.assertIn(MINUTELY_JOB, alert.summary)
        self.assertIn("60s", alert.detail)
        # A second sweep refreshes the same open alert instead of adding rows.
        self.assertEqual(
            check_scheduled_job_liveness(now=self.now + timedelta(seconds=60)), 1
        )
        self.assertEqual(self.overdue_alerts().count(), 1)

    def test_fresh_run_is_not_overdue(self):
        self.make_run(MINUTELY_JOB, started_ago=61, finished_ago=60)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertFalse(self.overdue_alerts().exists())

    def test_overdue_boundary_is_three_intervals(self):
        run = self.make_run(MINUTELY_JOB, started_ago=179, finished_ago=179)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        stale_at = self.now - timedelta(seconds=181)
        ScheduledJobRun.objects.filter(pk=run.pk).update(
            started_at=stale_at, heartbeat_at=stale_at, finished_at=stale_at
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)

    def test_overdue_factor_is_configurable(self):
        self.make_run(MINUTELY_JOB, started_ago=240, finished_ago=240)
        with override_settings(SCHEDULED_JOB_OVERDUE_FACTOR=5):
            self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)

    def test_running_job_with_live_lease_is_not_overdue(self):
        self.make_run(
            MINUTELY_JOB, started_ago=3600, heartbeat_ago=30, lease_seconds=300
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertFalse(self.overdue_alerts().exists())

    def test_running_job_with_expired_lease_is_overdue_when_stale(self):
        # A crashed worker whose lease expired long ago and was never reaped.
        self.make_run(
            MINUTELY_JOB, started_ago=3600, heartbeat_ago=3600, lease_seconds=30
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)
        alert = self.overdue_alerts().get()
        self.assertIn("overdue", alert.summary)

    def test_recently_crashed_run_is_not_overdue_before_threshold(self):
        self.make_run(
            MINUTELY_JOB, started_ago=60, heartbeat_ago=60, lease_seconds=30
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)

    def test_recent_finish_is_not_overdue_even_when_started_long_ago(self):
        self.make_run(
            MINUTELY_JOB, started_ago=3600, heartbeat_ago=20, finished_ago=10
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)

    def test_daily_job_uses_its_own_interval(self):
        run = self.make_run(DAILY_JOB, started_ago=2 * 86400, finished_ago=2 * 86400)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        stale_at = self.now - timedelta(days=4)
        ScheduledJobRun.objects.filter(pk=run.pk).update(
            started_at=stale_at, heartbeat_at=stale_at, finished_at=stale_at
        )
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)

    def test_resolves_when_job_runs_again_and_can_raise_again(self):
        self.make_run(MINUTELY_JOB, started_ago=600, finished_ago=590)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)
        alert = self.overdue_alerts().get()
        self.make_run(MINUTELY_JOB, started_ago=30, finished_ago=20)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)
        self.assertIsNotNone(alert.resolved_at)
        # The job stalls again later: a new open alert is raised.
        self.assertEqual(
            check_scheduled_job_liveness(now=self.now + timedelta(seconds=300)), 1
        )
        self.assertEqual(self.overdue_alerts().filter(is_resolved=False).count(), 1)
        self.assertEqual(self.overdue_alerts().count(), 2)

    def test_dead_lettered_jobs_are_left_to_the_dead_letter_alert(self):
        self.make_run(
            MINUTELY_JOB, started_ago=600, finished_ago=590, status=DEAD_LETTER
        )
        self.assertEqual(check_scheduled_job_dead_letters(now=self.now), 1)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertFalse(self.overdue_alerts().exists())
        dead_letter = Alert.objects.get(
            workspace=self.workspace,
            source_type="scheduled_job",
            source_id=MINUTELY_JOB,
        )
        self.assertFalse(dead_letter.is_resolved)

    def test_unscheduled_and_unrun_jobs_are_ignored(self):
        self.make_run("demo.custom.job", started_ago=864000, finished_ago=864000)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertFalse(self.overdue_alerts().exists())

    def test_each_active_workspace_gets_an_alert_but_inactive_is_skipped(self):
        second = create_workspace(
            name="Second Desk",
            owner=User.objects.create_user(email="second@example.com"),
        )
        inactive = create_workspace(
            name="Inactive Desk",
            owner=User.objects.create_user(email="inactive@example.com"),
        )
        Workspace.objects.filter(pk=inactive.pk).update(is_active=False)
        self.make_run(MINUTELY_JOB, started_ago=600, finished_ago=590)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 1)
        self.assertTrue(self.overdue_alerts(self.workspace).exists())
        self.assertTrue(self.overdue_alerts(second).exists())
        self.assertFalse(self.overdue_alerts(inactive).exists())
        # Running again resolves the alert in every workspace.
        self.make_run(MINUTELY_JOB, started_ago=20, finished_ago=10)
        self.assertEqual(check_scheduled_job_liveness(now=self.now), 0)
        self.assertFalse(
            Alert.objects.filter(
                source_type=OVERDUE_SOURCE_TYPE, is_resolved=False
            ).exists()
        )

    def test_maintain_scheduled_jobs_raises_overdue_alerts(self):
        self.make_run(MINUTELY_JOB, started_ago=600, finished_ago=590)
        summary = maintain_scheduled_jobs(now=self.now)
        self.assertEqual(summary, {"recovered": 0, "dead_letter": 0, "overdue": 1})
        alert = self.overdue_alerts().get()
        self.assertFalse(alert.is_resolved)

    def test_crashed_run_is_reaped_then_alerts_if_no_retry_runs(self):
        self.make_run(
            MINUTELY_JOB, started_ago=600, heartbeat_ago=600, lease_seconds=30
        )
        first = maintain_scheduled_jobs(now=self.now)
        self.assertEqual(first, {"recovered": 1, "dead_letter": 0, "overdue": 0})
        self.assertEqual(
            ScheduledJobRun.objects.get(name=MINUTELY_JOB).status, ABANDONED
        )
        second = maintain_scheduled_jobs(now=self.now + timedelta(seconds=200))
        self.assertEqual(second, {"recovered": 0, "dead_letter": 0, "overdue": 1})
        self.assertFalse(
            ScheduledJobRun.objects.filter(name=MINUTELY_JOB, status=RUNNING).exists()
        )