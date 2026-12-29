# 0080 - Scheduled-job liveness and overdue alerting

## Status

Accepted (Phase 12 follow-up - autonomous paper operation).

## Context

The scheduled job ledger (ADR 0063) detects three failure modes: an attempt
that raises (retried with backoff, then dead-lettered with a `service_health`
alert), an attempt whose worker crashed (lease expires, maintenance marks it
`abandoned` and the next tick retries), and an operator holding heartbeat and
queue health. None of these catches a job that simply stops being
scheduled. If Beat still ticks and workers are healthy, the
`record-celery-heartbeat` job succeeds, but a specific task can silently drop
out of the schedule, sit behind a misrouted queue, or have its periodic
runner stalled; its latest ledger row stays `succeeded` and nothing alerts.
For autonomous paper operation such a job (pending-order processing, safety
pauses, reconciliation, link lag, risk alerts) missing for an extended time
is a silent degradation.

## Decision

- **Liveness check keyed off the Beat schedule.**
  `apps.workspaces.jobs.check_scheduled_job_liveness(now=None)` reads
  `settings.CELERY_BEAT_SCHEDULE`, maps each task name (the same dotted name
  `@scheduled_job` records in `ScheduledJobRun.name`) to its interval in
  seconds (numeric schedules and `timedelta`; other schedule expressions are
  skipped), and inspects only jobs that have at least one recorded run. A job
  with no run has nothing to be overdue against and is ignored, as are
  recorded names that are no longer in the Beat schedule.
- **Overdue rule.** For each job, the latest run (by `started_at`, then
  `created_at`) is overdue when its last activity - the maximum of
  `started_at`, `heartbeat_at` and `finished_at` - is older than
  `SCHEDULED_JOB_OVERDUE_FACTOR` (default 3) times the scheduled interval.
  A run that is still `running` with an unexpired lease is never overdue. A
  dead-lettered latest run is skipped because the existing dead-letter alert
  already reports it. A crashed run whose lease expired is already
  `abandoned` after maintenance reaps it; its `finished_at` is set to the
  reap time, so it only turns overdue if the retry never runs within the
  threshold.
- **Alerts.** One `service_health` alert per active workspace and overdue
  job is raised or refreshed with source type `scheduled_job_overdue`
  (distinct from the dead-letter source type `scheduled_job` so resolving one
  never clears the other) and the job name (bounded to the column length) as
  the source id. The summary names the job; the detail gives the interval,
  last activity time, age and threshold and suggests checking Beat and the
  worker queue. Alerts resolve automatically as soon as the job records
  activity again or is removed from the Beat schedule; raising again after a
  later stall creates a new open alert.
- **Integrated with maintenance.** `maintain_scheduled_jobs` (run every
  minute by `apps.workspaces.tasks.maintain_scheduled_jobs`) now calls the
  liveness check after reaping stale leases and refreshing dead-letter alerts
  and returns `{"recovered": ..., "dead_letter": ..., "overdue": ...}`.

Proof tests are in `backend/tests/test_scheduled_job_liveness.py`: an overdue
job raises exactly one alert per active workspace and is refreshed on the
next sweep; fresh runs are quiet; the three-interval boundary is exact and
the factor is configurable through `SCHEDULED_JOB_OVERDUE_FACTOR`; a running
job with a live lease is not overdue while a crashed run with an expired
lease is once stale; a recent finish keeps an old start from alerting; daily
jobs use their own interval; the alert resolves when the job runs and raises
again after a later stall; dead-lettered jobs keep only their dead-letter
alert; unscheduled and never-run jobs are ignored; inactive workspaces are
skipped; `maintain_scheduled_jobs` reports the overdue count; and a crashed
run is reaped first and alerts only if no retry runs within the threshold.
`backend/tests/test_scheduled_jobs.py` is updated for the new `overdue` key.

## Consequences

- A periodic job that stops running while the rest of the system looks
  healthy now produces a visible, workspace-scoped alert that clears itself
  on recovery; no operator action is needed to resolve it.
- When Beat or every worker is down, the heartbeat service alert fires and,
  after three intervals, the overdue alerts for each tracked job also fire.
  This is redundant while the outage lasts but resolves itself on recovery;
  the alternative (suppressing liveness while the heartbeat is stale) would
  hide which jobs failed to resume.
- An operation that intentionally disables a scheduled task by removing it
  from `CELERY_BEAT_SCHEDULE` does not need to clean up alerts: the next
  sweep resolves them. Jobs whose schedule cannot be expressed in seconds
  are not liveness-checked.