# ADR 0011: Strategy Run Endpoint

## Status

Accepted (milestone 5).

## Context

The strategy runner interface (ADR 0010) lets backend code run a strategy
version in a sandbox and check its input and output. Clients need a REST
endpoint for the same action. Running executes user code, so the endpoint
must apply workspace isolation and role checks, and it must not expose
sandbox internals to the caller.

## Decision

1. **Route.**
   - `POST /api/v1/workspaces/{workspace_id}/strategies/{strategy_id}/versions/{version_id}/run/`
   - Body: `{"prices": [100, 101, ...], "parameters": {...}}`. `prices` is
     required and must be a non-empty list of numbers. `parameters` is
     optional and must be an object; it overrides the version's default
     parameters key by key.
   - Response (200): `{"signals": [-1, 0, 1, ...]}` with one entry per price.

2. **Access and roles.**
   - The same checks as ADR 0009 apply: a non-member gets 404, and the
     strategy and version must belong to the workspace and strategy in the
     URL (404 otherwise).
   - Owners, admins and members can run. A viewer gets 403 because a run
     executes code and uses worker resources. The shared message in
     `require_write_role` is now "Your role in this workspace is read-only."

3. **Error mapping.**
   - Serializer failures (missing or non-numeric prices, non-object
     parameters) return 400 with the field name.
   - `StrategyInputError` from the runner validation returns 400 with
     `{"detail": "<reason>"}`, before any runner is called.
   - `StrategySandboxError` and `StrategyOutputError` return 502 with a
     generic `{"detail": "The strategy sandbox failed."}`. The real error is
     written to the server log with a warning, so stderr excerpts and
     internal details never reach the client.

4. **Runner injection for tests.**
   - The view calls `apps.strategies.views.get_runner()`, which returns a
     `DockerSandboxRunner`. Tests patch this function to return a
     `FakeStrategyRunner`, so API tests need no Docker and never execute
     strategy code.

5. **No persistence.**
   - A run does not create a database row. Backtest runs will store their own
     result rows in a later milestone.

## Consequences

- The endpoint is ready for a strategy editor "Run" button and for the later
  backtest submission flow.
- Sandbox failures look the same to the client. Operators find details in
  the server log.
- A run result is not saved, so a client that needs history must submit a
  backtest later.
