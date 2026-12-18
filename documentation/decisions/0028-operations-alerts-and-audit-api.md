# ADR 0028: Operations Alerts and Audit Log API

## Status

Accepted.

## Context

Workspaces kept an append-only audit log in the database, but users could not
read it through the API or dashboard. Automatic paper strategy failures and
risk limit blocks were only visible in each link's `last_error` column. An
operator needs a workspace view of recent events and open problems.

## Decision

1. **Alert model.**
   - `workspaces.Alert` stores workspace, kind (`risk_limit` or
     `link_failure`), summary, detail, source type and source id, resolved flag
     and timestamps.
   - A partial unique constraint keeps at most one open alert per workspace,
     kind and source. Repeating the same failure updates the open row instead
     of creating duplicates.
   - `raise_alert` and `resolve_alerts` are service functions in the
     workspaces app.

2. **Paper trading integration.**
   - A failed strategy link bar (sandbox failure, strategy input error,
     concurrency or risk block) opens an alert. Messages about risk limits or
     insufficient cash use kind `risk_limit`; other failures use
     `link_failure`.
   - The next successful bar for that link resolves its open alerts.
   - A pending limit order rejected at fill time opens a `risk_limit` alert
     for the order.
   - Alert storage failures are logged and do not fail order processing.

3. **API and dashboard.**
   - `GET /api/v1/workspaces/{workspace_id}/alerts/` lists alerts. Query
     `status` is `open` (default), `resolved` or `all`.
   - `POST .../alerts/{alert_id}/resolve/` marks an open alert resolved.
     Viewers can read alerts; owners, admins and members can resolve them.
   - `GET /api/v1/workspaces/{workspace_id}/audit/` lists recent audit events,
     newest first. Optional query `action` filters one action name and `limit`
     caps rows at 200 (default 100).
   - Non-members get 404. The `/operations` dashboard page shows open alerts
     with a resolve button and the recent audit log for a selected workspace.
   - Audit events stay append-only. Resolving an alert changes only the alert
     row.

## Consequences

- Operators can see link failures and risk blocks in one workspace view
  instead of checking each account link.
- Alerts are not emailed or pushed to external systems. Email and chat
  notifications are later work.
- Tests in `tests/test_operations_api.py` cover alert deduplication, status
  filtering, roles, audit filtering and paper link alert creation and
  resolution.
