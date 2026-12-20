# 0033 — Alert email and webhook delivery

## Context

Workspace alerts were visible only in the app. Operators needed email and
webhook notices, without duplicate messages on repeated failures.

## Decision

Add `WorkspaceNotificationSettings` and `AlertDelivery` in the workspaces app.
Settings are read and changed through
`/api/v1/workspaces/{workspace_id}/notifications/`. Email is enabled by
default and goes to active workspace owners and admins. One optional webhook
URL per workspace receives JSON for each event.

`raise_alert`, `resolve_alerts` and `resolve_alert` schedule delivery after
the transaction commits. For each event the service creates one delivery row
per channel and recipient. A unique constraint on
`(alert, channel, event, recipient)` deduplicates repeated open updates and
repeated resolve calls. Webhook payloads include `event` (`opened` or
`resolved`) and alert fields. Delivery errors are stored with status `failed`
and do not block other recipients or trading.

## Consequences

Alert updates never resend an open notice or a resolve notice. Email outages
and webhook failures stay visible in delivery records. Adding another channel
later uses the same deduplication key. Outbound webhook calls use
`ALERT_WEBHOOK_TIMEOUT_SECONDS`.
