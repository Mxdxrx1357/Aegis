# ADR 0009: Workspace-Scoped Strategy API

## Status

Accepted (milestone 5).

## Context

ADR 0008 added workspace-scoped `Strategy` and immutable `StrategyVersion`
models. Clients need REST endpoints to list and create strategies and to read
and add versions. Workspaces have four roles: owner, admin, member and viewer.
The API must enforce workspace isolation and the role rules on the server, not
in the client.

## Decision

1. **Routes nested under the workspace.**
   - `GET/POST /api/v1/workspaces/{workspace_id}/strategies/`
   - `GET /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/`
   - `GET/POST /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/`
   - `GET /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/`
   - The workspace id is always in the URL; the server ignores any workspace
     or creator id sent in the body.

2. **Membership check first.**
   - `apps.workspaces.access.get_membership_or_404` looks up the caller's
     membership for the workspace id. A missing membership returns 404, so a
     workspace id from another tenant does not reveal whether it exists.
   - Strategies and versions are always filtered by the workspace and strategy
     in the URL. An id from another workspace returns 404.

3. **Role checks on writes.**
   - Owners, admins and members can create strategies and versions.
   - Viewers can read strategies and versions but get 403 on any create.
   - `apps.workspaces.access.require_write_role` holds the role check in one
     place so later workspace-scoped endpoints use the same rule.
   - Unauthenticated callers get 403 from the existing session auth default.

4. **Version endpoints are read and create only.**
   - Versions have no `PUT`, `PATCH` or `DELETE` endpoint. DRF returns
     `405 Method Not Allowed` for those methods. This matches the immutable
     `StrategyVersion` model.
   - Strategies also have no update or delete endpoint yet.

5. **Services keep business rules.**
   - Views validate the request body with serializers, then call
     `create_strategy` and `add_strategy_version`. Service `ValidationError`
     becomes a DRF 400 response with the same field keys.
   - `code` is sent and stored as text without trimming. A whitespace-only
     code is rejected with a 400 on `code`.

6. **Response shape.**
   - A strategy returns `id`, `workspace_id`, `name`, `description`,
     `created_by_id`, `created_at`, `updated_at`.
   - A version returns `id`, `strategy_id`, `version`, `code`, `parameters`,
     `created_by_id`, `created_at`, newest first in lists.

## Consequences

- The strategy API is ready for a later strategy editor UI and a backtest
  submission endpoint.
- Later workspace-scoped apps can reuse `get_membership_or_404` and
  `require_write_role`.
- Strategy rename, archive and version delete are outside the current scope.
  A new decision is needed if any of them should be allowed.
