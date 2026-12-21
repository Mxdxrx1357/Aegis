# 0035 — Alert delivery retries, quiet hours and severity routing

## Context

Alert delivery sent email and webhook messages once and recorded failures.
Users could not retry a failed delivery, test a channel, route only important
alerts to a channel, or avoid non-urgent messages at night.

## Decision

Extend `AlertDelivery` with `attempt_count`, `last_attempt_at`,
`next_attempt_at` and the statuses `retrying` and `deferred`.
`WorkspaceNotificationSettings` gets `quiet_hours_start`, `quiet_hours_end`,
`email_min_severity` and `webhook_min_severity`.

- Alert kinds map to three severities: `info`, `warning` and `critical`.
  Link failures, risk limits and data quality are warnings. Safety pauses are
  critical. Test alerts are info.
- Each channel has a minimum severity. A lower-severity alert creates no
  delivery row for that channel.
- Quiet hours use UTC. Warning and info alerts are stored as `deferred` and
  send when quiet hours end. Critical alerts ignore quiet hours.
- A failed attempt becomes `retrying` and gets exponential backoff
  (`ALERT_RETRY_BASE_SECONDS`, capped by `ALERT_RETRY_MAX_SECONDS`). After
  `ALERT_DELIVERY_MAX_ATTEMPTS` attempts it becomes `failed`.
- The Celery Beat task `process_alert_deliveries` sends due deferred and
  retrying rows every minute.
- `GET /api/v1/workspaces/{workspace_id}/notifications/deliveries/` lists
  delivery attempts. The default filter returns failed, retrying and deferred
  rows.
- `POST /api/v1/workspaces/{workspace_id}/notifications/test/` sends one test
  alert through every enabled channel. It ignores quiet hours and severity
  thresholds so the user can verify the channel. It needs at least one enabled
  channel and writes the audit event `workspace.notification_test_sent`.

## Consequences

Repeated open alert updates stay deduplicated. Delivery failures no longer
need manual database edits. Quiet hours can delay a warning, so critical
safety pauses still need a critical severity path. Test sends leave resolved
test alerts in the alert history.
