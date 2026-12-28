# 0063 - Scheduled job ledger with leases, retries and dead letters

## Status

Accepted (M6 - Real-time orchestration).

## Context

Phase 8 asks for worker health monitoring, job leases and heartbeats, retry
policies, dead-letter handling and recovery after process crashes. Periodic
Celery tasks (paper scans, order processing, market data sync and repair,
alert delivery, reports and maintenance) were scheduled by Beat with no
record of whether they ran. A task that kept failing retried silently every
tick; nothing detected a job that stopped running entirely; and a crashed
worker left no trace.

## Decision

1. **Ledger model.** `ScheduledJobRun` (workspaces migration 0029) records
   one attempt of a periodic job: name, status (`running`, `succeeded`,
   `failed`, `abandoned`, `dead_letter`, `acknowledged`), attempt number,
   worker host label, `started_at`, `heartbeat_at`, `lease_expires_at`,
   `finished_at`, `next_retry_at`, `error`, JSON `result` and, for
   acknowledgements, actor and time. A partial unique constraint allows only
   one `running` row per job name, so the row is the lease. Check
   constraints cover the status list and a positive attempt number.

2. **Lease execution.** `apps.workspaces.jobs.run_scheduled_job(name, func)`
   skips the tick and returns `None` when another worker holds a live lease,
   when the job is dead-lettered, or while a retry backoff has not elapsed.
   Otherwise it creates the `running` row and calls `func`; success stores a
   JSON-safe copy of the return value, failure stores the error text and
   re-raises. A retry delay grows as
   `SCHEDULED_JOB_RETRY_BASE_SECONDS * 2 ** (attempt - 1)`, capped at
   `SCHEDULED_JOB_RETRY_MAX_SECONDS`. After
   `SCHEDULED_JOB_MAX_ATTEMPTS` consecutive failures the attempt is recorded
   as `dead_letter` instead of `failed`.

3. **Heartbeats and crash recovery.** `heartbeat_scheduled_job(name)` extends
   the lease (default `SCHEDULED_JOB_LEASE_SECONDS` = 300) for long jobs.
   `recover_stale_scheduled_jobs` marks `running` rows whose lease expired as
   `abandoned` with "Lease expired before the job finished." The next tick
   retries immediately with attempt + 1; if no attempts remain it records a
   `dead_letter` row without running. A new Beat task
   `apps.workspaces.tasks.maintain_scheduled_jobs` runs every minute, reaps
   stale leases and refreshes dead-letter alerts.

4. **Dead-letter alerts and acknowledgement.** `check_scheduled_job_dead_letters`
   raises one `service_health` alert per active workspace per dead-lettered
   job (source type `scheduled_job`), and resolves it once the dead letter is
   cleared or acknowledged. `acknowledge_scheduled_job_dead_letter(name,
   actor=, workspace=)` moves the dead-letter rows to `acknowledged`,
   resolves the alert, records audit event
   `scheduled_job.dead_letter_acknowledged` and lets the next tick run the
   job again from attempt 1. `POST
   /api/v1/workspaces/{workspace_id}/scheduled-jobs/{job_name}/acknowledge/`
   exposes this to workspace owners and admins (members and viewers get 403;
   non-members and unknown job names get 404).

5. **Wrapping.** Periodic tasks in workspaces, paper trading, brokers,
   markets, strategies, mailer and reporting are decorated with
   `@scheduled_job` under `@shared_task`. The decorator names the job after
   the task's module and qualified name and returns the task's value
   unchanged. Ad-hoc tasks that react to one candle, order or instrument
   event are not wrapped because they are not scheduled jobs.

6. **Health surface.** `service_health()` (and `GET .../system-health/`)
   adds `jobs` (latest attempt plus up to five recent runs per job, with a
   `stale` flag for expired leases), `jobs_status` and `dead_letter_jobs`.
   Any unacknowledged dead letter makes the overall status `error`.

## Consequences

- Every periodic task attempt is visible with timing, result or error, and
  overlapping ticks do not run twice.
- A crashed worker no longer blocks a job: its lease expires, the attempt is
  abandoned and the next tick retries. Repeated failures stop at the
  dead-letter threshold and raise a service-health alert instead of failing
  silently forever.
- Tasks must be able to run idempotently within a tick: a tick that loses the
  lease returns `None`, and a job that is skipped or dead-lettered does not
  raise into Celery.
- Attempt counts are consecutive per job name; any success resets the count.
  Acknowledging a dead letter resumes the job for every workspace, although
  the audit row is recorded in the acknowledging workspace.
- The ledger is not a workflow engine: it does not pass results between
  jobs, prioritise queues or route to separate workers. Workload isolation
  and prioritisation (separate queues/workers) remain deployment concerns.
