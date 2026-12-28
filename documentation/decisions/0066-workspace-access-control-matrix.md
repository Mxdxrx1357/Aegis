# 0066 - Exhaustive workspace access-control matrix

## Status

Accepted (M7 - Multi-user platform completion).

## Context

Phase 9 asks that multiple users can operate independent research and
paper-trading environments without cross-workspace access. Workspace-scoped
endpoints already resolve the caller's membership with
`get_membership_or_404` and check write roles with `require_write_role`,
and `backend/tests/test_workspace_security.py` checks a sample of routes.

A sampled test lets a new workspace route ship without a membership or role
check. Manual inspection of all 119 workspace routes and their view classes
found no unprotected view, but the guarantee was only as fresh as the last
manual review.

## Decision

Add `backend/tests/test_workspace_access_matrix.py`, which walks the Django
URL resolver at test time for every pattern under
`api/v1/workspaces/<uuid:workspace_id>/` and issues every method each view
implements. New routes are therefore covered the moment they are registered.

The matrix checks:

- A signed-in non-member gets 404 for every method on every workspace route
  (more than 110 method checks), before request validation or object lookup.
- A viewer gets 403 for every state-changing method (POST, PUT, PATCH,
  DELETE) on every workspace route except two documented groups.
- Two documented exceptions are tested explicitly instead of silently skipped:
  - `VIEWER_ALLOWED_WRITES`: compute-only POSTs (`portfolio-simulate`,
    `portfolio-optimize`, `check-code`) and per-user alert read markers
    (`workspace-alert-read`, `workspace-alert-read-all`). They save no
    workspace state and must not be denied by role.
  - `OWNERSHIP_SCOPED_WRITES`: comment deletion, where an author may delete
    their own comment regardless of role. A random id must return 403 or 404
    (never 2xx or 5xx), and a dedicated test with real comments proves a
    viewer can delete their own comment (204), cannot delete another
    author's comment (403) and cannot delete a comment from another
    workspace (404).
- The allowlist stays honest: every allowlisted route name must still exist in
  the resolver, and object-scoped routes are exercised with placeholder ids.

## Consequences

- Adding a workspace route without a membership check fails the suite
  automatically.
- Adding a route that a viewer should legitimately call requires an explicit
  allowlist entry in the test and a matching rationale, so role exceptions are
  reviewed rather than accidental.
- Routes with extra path parameters are exercised with random ids: the role
  check must run before object lookup, so an outsider still gets 404 and a
  viewer still gets 403 even for objects that do not exist. Views that look up
  an object first and only then check the caller's role will fail the matrix
  and should move the membership and role checks to the top of the handler.
