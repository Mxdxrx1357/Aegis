"""Scheduled job ledger: leases, heartbeats, retries and dead letters.

Periodic Celery tasks are wrapped with ``@scheduled_job`` so every attempt is
recorded in ``ScheduledJobRun``. Ad-hoc tasks that react to a single candle
or order are not wrapped.
"""

import functools
import hashlib
import json
import logging
import socket
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import ScheduledJobRun

logger = logging.getLogger(__name__)

RUNNING = ScheduledJobRun.Status.RUNNING
SUCCEEDED = ScheduledJobRun.Status.SUCCEEDED
FAILED = ScheduledJobRun.Status.FAILED
ABANDONED = ScheduledJobRun.Status.ABANDONED
DEAD_LETTER = ScheduledJobRun.Status.DEAD_LETTER
ACKNOWLEDGED = ScheduledJobRun.Status.ACKNOWLEDGED

# Alert source type for jobs that stopped running on schedule. It is separate
# from the dead-letter source type ("scheduled_job") so resolving one kind of
# alert never clears the other.
OVERDUE_SOURCE_TYPE = "scheduled_job_overdue"


def _lease_seconds() -> int:
    return max(1, int(getattr(settings, "SCHEDULED_JOB_LEASE_SECONDS", 300)))


def _max_attempts() -> int:
    return max(1, int(getattr(settings, "SCHEDULED_JOB_MAX_ATTEMPTS", 3)))


def _retry_delay_seconds(attempt: int) -> int:
    base = max(1, int(getattr(settings, "SCHEDULED_JOB_RETRY_BASE_SECONDS", 60)))
    maximum = max(base, int(getattr(settings, "SCHEDULED_JOB_RETRY_MAX_SECONDS", 3600)))
    return min(maximum, base * (2 ** max(0, int(attempt) - 1)))


def _worker_name() -> str:
    return (getattr(settings, "HOSTNAME_FOR_HEARTBEATS", "") or socket.gethostname() or "")[:200]


def _json_result(value) -> dict:
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return {"value": str(value)[:2000]}
    return {"value": value}


def heartbeat_scheduled_job(name: str, *, now=None) -> bool:
    """Extend the lease of the running attempt for ``name``."""
    now = now or timezone.now()
    return bool(
        ScheduledJobRun.objects.filter(name=name, status=RUNNING).update(
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=_lease_seconds()),
        )
    )


def recover_stale_scheduled_jobs(*, now=None) -> int:
    """Mark running attempts whose lease expired as abandoned."""
    now = now or timezone.now()
    stale = list(
        ScheduledJobRun.objects.filter(status=RUNNING, lease_expires_at__lt=now).values_list(
            "id", "attempt"
        )
    )
    recovered = 0
    for run_id, attempt in stale:
        updated = ScheduledJobRun.objects.filter(pk=run_id, status=RUNNING).update(
            status=ABANDONED,
            finished_at=now,
            next_retry_at=None,
            error="Lease expired before the job finished.",
        )
        recovered += updated
    return recovered


def run_scheduled_job(name: str, func, *, now=None, max_attempts: int | None = None):
    """Run ``func`` under the lease for job ``name`` and return its value.

    Returns ``None`` without calling ``func`` when another worker holds a
    live lease, when the job is dead-lettered, or when a retry backoff has not
    elapsed yet. Exceptions from ``func`` are recorded and re-raised.
    """
    now = now or timezone.now()
    limit = max(1, int(max_attempts if max_attempts is not None else _max_attempts()))
    lease = _lease_seconds()

    running = ScheduledJobRun.objects.filter(name=name, status=RUNNING).first()
    if running is not None:
        if running.lease_expires_at >= now:
            return None
        # The worker holding the lease disappeared; recover it and retry below.
        recover_stale_scheduled_jobs(now=now)

    latest = (
        ScheduledJobRun.objects.filter(name=name).order_by("-started_at", "-created_at").first()
    )
    if latest is not None:
        if latest.status == DEAD_LETTER:
            return None
        if latest.status in (FAILED, ABANDONED):
            if latest.next_retry_at is not None and latest.next_retry_at > now:
                return None
    if latest is not None and latest.status in (FAILED, ABANDONED):
        attempt = latest.attempt + 1
    else:
        attempt = 1

    if attempt > limit:
        # The previous attempt was abandoned after using the last allowed try.
        try:
            with transaction.atomic():
                ScheduledJobRun.objects.create(
                    name=name,
                    status=DEAD_LETTER,
                    attempt=attempt,
                    worker=_worker_name(),
                    started_at=now,
                    heartbeat_at=now,
                    lease_expires_at=now,
                    finished_at=now,
                    error=(latest.error if latest is not None else "")
                    or "Maximum attempts reached.",
                )
        except IntegrityError:
            logger.warning("Could not record dead letter for job %s", name)
        return None

    try:
        with transaction.atomic():
            run = ScheduledJobRun.objects.create(
                name=name,
                status=RUNNING,
                attempt=attempt,
                worker=_worker_name(),
                started_at=now,
                heartbeat_at=now,
                lease_expires_at=now + timedelta(seconds=lease),
            )
    except IntegrityError:
        # Another worker started the same job between our check and insert.
        return None

    try:
        value = func()
    except Exception as exc:  # noqa: BLE001 - recorded in the ledger and re-raised
        finished = timezone.now()
        dead = attempt >= limit
        ScheduledJobRun.objects.filter(pk=run.pk).update(
            status=DEAD_LETTER if dead else FAILED,
            finished_at=finished,
            heartbeat_at=finished,
            error=f"{type(exc).__name__}: {exc}"[:2000],
            next_retry_at=None
            if dead
            else finished + timedelta(seconds=_retry_delay_seconds(attempt)),
        )
        raise
    finished = timezone.now()
    ScheduledJobRun.objects.filter(pk=run.pk).update(
        status=SUCCEEDED,
        finished_at=finished,
        heartbeat_at=finished,
        result=_json_result(value),
        next_retry_at=None,
    )
    return value


def scheduled_job(func=None, *, name: str | None = None, max_attempts: int | None = None):
    """Decorator that runs a periodic task under its job lease.

    Use below ``@shared_task``; calls without a name use the task's module
    and function name, which matches the Celery task name.
    """

    def decorate(target):
        job_name = name or f"{target.__module__}.{target.__qualname__}"

        @functools.wraps(target)
        def wrapper(*args, **kwargs):
            return run_scheduled_job(
                job_name,
                lambda: target(*args, **kwargs),
                max_attempts=max_attempts,
            )

        wrapper.scheduled_job_name = job_name
        return wrapper

    if func is not None:
        return decorate(func)
    return decorate


def _dead_letter_source_id(name: str) -> str:
    """Return the alert source id for a job, bounded to the column length."""
    if len(name) <= 64:
        return name
    return "sha1:" + hashlib.sha1(name.encode("utf-8")).hexdigest()


def check_scheduled_job_dead_letters(*, now=None) -> int:
    """Raise or resolve service-health alerts for dead-lettered jobs."""
    from .models import Alert, Workspace
    from .services import raise_alert, resolve_alerts

    dead: dict[str, ScheduledJobRun] = {}
    for run in ScheduledJobRun.objects.filter(status=DEAD_LETTER).order_by(
        "name", "-started_at", "-created_at"
    ):
        dead.setdefault(run.name, run)
    dead_source_ids = {_dead_letter_source_id(name) for name in dead}

    for workspace in Workspace.objects.filter(is_active=True):
        open_alerts = Alert.objects.filter(
            workspace=workspace,
            kind=Alert.Kind.SERVICE_HEALTH,
            source_type="scheduled_job",
            is_resolved=False,
        )
        for alert in open_alerts:
            if alert.source_id not in dead_source_ids:
                resolve_alerts(
                    workspace=workspace,
                    source_type="scheduled_job",
                    source_id=alert.source_id,
                    kind=Alert.Kind.SERVICE_HEALTH,
                )
        for name in sorted(dead):
            run = dead[name]
            raise_alert(
                workspace=workspace,
                kind=Alert.Kind.SERVICE_HEALTH,
                summary=f"Background job stopped: {name}"[:200],
                detail=(
                    f"Job {name} failed {run.attempt} times in a row and is "
                    f"dead-lettered. Last error: {run.error or 'unknown'}. "
                    "Acknowledge it to let the job run again."
                ),
                source_type="scheduled_job",
                source_id=_dead_letter_source_id(name),
            )
    return len(dead)


def _beat_job_intervals() -> dict[str, float]:
    """Return the expected interval in seconds for every scheduled task.

    Entries come from ``settings.CELERY_BEAT_SCHEDULE`` keyed by task name,
    which is the name ``@scheduled_job`` records in the ledger. Entries
    whose schedule is not a number of seconds or a ``timedelta`` (for
    example crontab expressions) are skipped.
    """
    schedule = getattr(settings, "CELERY_BEAT_SCHEDULE", {}) or {}
    intervals: dict[str, float] = {}
    for entry in schedule.values():
        if not isinstance(entry, dict):
            continue
        task = entry.get("task")
        raw = entry.get("schedule")
        seconds = None
        if isinstance(raw, timedelta):
            seconds = raw.total_seconds()
        elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
            seconds = float(raw)
        if task and seconds is not None and seconds > 0:
            intervals[str(task)] = seconds
    return intervals


def _overdue_factor() -> float:
    try:
        factor = float(getattr(settings, "SCHEDULED_JOB_OVERDUE_FACTOR", 3))
    except (TypeError, ValueError):
        factor = 3.0
    return max(1.0, factor)


def _last_activity(run: ScheduledJobRun):
    """Return the latest timestamp at which ``run`` showed activity."""
    return max(
        stamp
        for stamp in (run.started_at, run.heartbeat_at, run.finished_at)
        if stamp is not None
    )


def overdue_scheduled_jobs(*, now=None) -> dict[str, dict]:
    """Return read-only details for each Beat-scheduled job that is overdue.

    The rule matches ``check_scheduled_job_liveness``: jobs that have run
    at least once, are listed in ``CELERY_BEAT_SCHEDULE``, are not
    dead-lettered and are not running with a live lease are overdue when their
    last activity is older than the overdue factor times their interval. Keys
    are task names; values hold the interval, threshold, last activity, age
    and last run status. Nothing is written.
    """
    now = now or timezone.now()
    intervals = _beat_job_intervals()
    if not intervals:
        return {}
    factor = _overdue_factor()
    latest: dict[str, ScheduledJobRun] = {}
    for run in ScheduledJobRun.objects.filter(name__in=list(intervals)).order_by(
        "name", "-started_at", "-created_at"
    ):
        latest.setdefault(run.name, run)
    overdue: dict[str, dict] = {}
    for name, run in latest.items():
        if run.status == DEAD_LETTER:
            continue
        interval = intervals[name]
        threshold = interval * factor
        if run.status == RUNNING and run.lease_expires_at >= now:
            continue
        activity = _last_activity(run)
        age = (now - activity).total_seconds()
        if age > threshold:
            overdue[name] = {
                "name": name,
                "status": run.status,
                "interval_seconds": interval,
                "threshold_seconds": threshold,
                "last_activity_at": activity,
                "age_seconds": int(age),
            }
    return overdue


def check_scheduled_job_liveness(*, now=None) -> int:
    """Raise or resolve service-health alerts for scheduled jobs that stalled.

    A job listed in ``CELERY_BEAT_SCHEDULE`` that has run at least once is
    overdue when its last activity (start, heartbeat or finish of its latest
    attempt) is older than the overdue factor (three by default) times its
    scheduled interval, unless that attempt is still running with a live
    lease. Dead-lettered jobs are skipped because they already raise their own
    alert. One alert per active workspace and overdue job is kept open under
    the ``scheduled_job_overdue`` source type and resolved automatically
    once the job runs again.
    """
    from .models import Alert, Workspace
    from .services import raise_alert, resolve_alerts

    now = now or timezone.now()
    overdue = overdue_scheduled_jobs(now=now)
    overdue_source_ids = {_dead_letter_source_id(name) for name in overdue}
    for workspace in Workspace.objects.filter(is_active=True):
        open_alerts = Alert.objects.filter(
            workspace=workspace,
            kind=Alert.Kind.SERVICE_HEALTH,
            source_type=OVERDUE_SOURCE_TYPE,
            is_resolved=False,
        )
        for alert in open_alerts:
            if alert.source_id not in overdue_source_ids:
                resolve_alerts(
                    workspace=workspace,
                    source_type=OVERDUE_SOURCE_TYPE,
                    source_id=alert.source_id,
                    kind=Alert.Kind.SERVICE_HEALTH,
                )
        for name in sorted(overdue):
            item = overdue[name]
            raise_alert(
                workspace=workspace,
                kind=Alert.Kind.SERVICE_HEALTH,
                summary=f"Background job overdue: {name}"[:200],
                detail=(
                    f"Job {name} is scheduled every {item['interval_seconds']:g}s "
                    f"but its last recorded activity was at "
                    f"{item['last_activity_at'].isoformat()} "
                    f"({item['age_seconds']}s ago, overdue after "
                    f"{item['threshold_seconds']:g}s without a run). Check that "
                    "Celery Beat schedules it and a worker is consuming its queue."
                ),
                source_type=OVERDUE_SOURCE_TYPE,
                source_id=_dead_letter_source_id(name),
            )
    return len(overdue)


def scheduled_job_health(*, now=None, history: int = 5) -> list[dict]:
    """Return the latest attempt and recent history for every recorded job."""
    now = now or timezone.now()
    latest_by_name: dict[str, ScheduledJobRun] = {}
    runs_by_name: dict[str, list[ScheduledJobRun]] = {}
    for run in ScheduledJobRun.objects.order_by("name", "-started_at", "-created_at"):
        if run.name not in latest_by_name:
            latest_by_name[run.name] = run
        bucket = runs_by_name.setdefault(run.name, [])
        if len(bucket) < history:
            bucket.append(run)
    jobs = []
    for name in sorted(latest_by_name):
        latest = latest_by_name[name]
        jobs.append(
            {
                "name": name,
                "status": latest.status,
                "attempt": latest.attempt,
                "started_at": latest.started_at.isoformat(),
                "heartbeat_at": latest.heartbeat_at.isoformat(),
                "lease_expires_at": latest.lease_expires_at.isoformat(),
                "finished_at": latest.finished_at.isoformat() if latest.finished_at else None,
                "next_retry_at": latest.next_retry_at.isoformat() if latest.next_retry_at else None,
                "error": latest.error,
                "result": latest.result,
                "stale": latest.status == RUNNING and latest.lease_expires_at < now,
                "recent_runs": [
                    {
                        "id": str(item.id),
                        "status": item.status,
                        "attempt": item.attempt,
                        "started_at": item.started_at.isoformat(),
                        "finished_at": item.finished_at.isoformat() if item.finished_at else None,
                        "error": item.error,
                    }
                    for item in runs_by_name[name]
                ],
            }
        )
    return jobs


def acknowledge_scheduled_job_dead_letter(
    name: str, *, actor=None, workspace=None, now=None
) -> int:
    """Clear dead-letter state for ``name`` so the next tick runs it again."""
    from .models import Alert, Workspace
    from .services import record_audit_event, resolve_alerts

    now = now or timezone.now()
    cleared = ScheduledJobRun.objects.filter(name=name, status=DEAD_LETTER).update(
        status=ACKNOWLEDGED,
        acknowledged_at=now,
        acknowledged_by=actor,
    )
    if not cleared:
        return 0
    source_id = _dead_letter_source_id(name)
    targets = [workspace] if workspace is not None else Workspace.objects.filter(is_active=True)
    for target in targets:
        resolve_alerts(
            workspace=target,
            source_type="scheduled_job",
            source_id=source_id,
            kind=Alert.Kind.SERVICE_HEALTH,
        )
    if workspace is not None:
        record_audit_event(
            workspace=workspace,
            action="scheduled_job.dead_letter_acknowledged",
            actor=actor,
            target_type="scheduled_job",
            target_id=name,
            metadata={"cleared": cleared},
        )
    return cleared


def maintain_scheduled_jobs(*, now=None) -> dict:
    """Reap expired leases and refresh dead-letter and overdue alerts."""
    now = now or timezone.now()
    recovered = recover_stale_scheduled_jobs(now=now)
    dead = check_scheduled_job_dead_letters(now=now)
    overdue = check_scheduled_job_liveness(now=now)
    return {"recovered": recovered, "dead_letter": dead, "overdue": overdue}
