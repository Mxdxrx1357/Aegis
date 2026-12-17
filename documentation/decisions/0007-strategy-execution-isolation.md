# ADR 0007: Strategy Execution Isolation

## Status

Accepted (milestone 5).

## Context

Strategies are user-submitted Python code. The architecture says strategy code
never runs in the Django process. A strategy must not reach the database,
other tenants' data, credentials, the network or the host filesystem. It must
not use unlimited CPU time, wall time or memory, and one run must not affect
another run.

The architecture requires an ADR for the exact sandbox mechanism before
strategy execution is built. v0.1 already uses Docker for local services
(PostgreSQL, Redis) and explicitly excludes Kubernetes and Kafka.

## Decision

1. **One short-lived container per strategy run.**
   - A dedicated sandbox image runs the strategy code. The image is built
     from a minimal Python base with only the numerical libraries the engine
     needs. The image has no Django, no database driver and no secrets.
   - The worker starts the container with:
     - `--network none` (no network access),
     - `--read-only` root filesystem, with a small writable `tmpfs` on `/tmp`,
     - a non-root user,
     - `--memory`, `--cpus` and `--pids-limit` limits,
     - no host volume mounts.
   - The container receives no database URL, broker URL or Django settings.
     The only environment variables are minimal runtime ones (`PATH`,
     locale).

2. **Data crosses the boundary as JSON.**
   - Input: one JSON document on stdin with the strategy source text,
     parameters and the market data arrays prepared by the worker. Values
     arrive as lists of numbers or strings, never as database cursors.
   - Output: one JSON document on stdout with the strategy results. The
     worker validates it against a schema before use. Output size has a cap;
     a larger output fails the run.
   - stderr is captured for logs and truncated. A non-zero exit code means
     the run failed.

3. **Limits are enforced twice.**
   - The container runtime enforces memory, CPU and process limits.
   - The worker enforces a wall-clock timeout and kills the container when it
     expires. A stuck strategy cannot hold a worker slot forever.

4. **Fresh state per run.**
   - Each run gets a new container. Files written to `/tmp` are discarded
     with the container. Parallel runs cannot see each other's data.
   - The result is deterministic for the same input arrays and parameters.

5. **No fallback on the host.**
   - If Docker is not available, the run fails with a clear error. The code
     never falls back to `exec`, `eval` or a host subprocess inside the Django
     or Celery process.

Alternatives rejected:

- **In-process `exec` in Django or Celery:** no isolation, full access to
  settings and database connections.
- **Host subprocess with OS resource limits:** no network or filesystem
  isolation, and resource limits are weak or absent on Windows.
- **Kubernetes Jobs or a separate microservice:** out of scope for v0.1
  (ADR 0001).

## Consequences

- The backtesting and paper trading milestones call one sandbox runner
  service that owns the container lifecycle. Neither app imports strategy
  code.
- Market data is copied into the run as arrays, so strategies cannot query
  the database or a provider API. Large backtests need an efficient array
  encoding (plain lists first; a compact typed encoding later if size demands
  it).
- Strategy tests use a fake runner. A real sandbox integration test needs
  Docker and runs only as an opt-in check.
- Container start cost is tens to hundreds of milliseconds per run. That is
  acceptable for backtests, and paper trading batches evaluations on a
  schedule.
- The sandbox image and runner are built in the strategy/backtesting
  milestones. Milestone 5 delivers the pure analytics engine and this
  decision.
