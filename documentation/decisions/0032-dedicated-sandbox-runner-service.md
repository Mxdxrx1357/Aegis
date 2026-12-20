# 0032 — Dedicated sandbox runner service

## Context

The production worker mounted `/var/run/docker.sock`. A compromise of the
Celery worker would give effective host root access through Docker. Quotas
and auditing were split across workers.

## Decision

Add a dedicated `runner` Compose service. Only this service mounts the Docker
socket and builds from `infrastructure/docker/worker.Dockerfile` (the runner
image with the Docker CLI). It serves:

- `GET /healthz` for liveness.
- `POST /v1/runs` with `Authorization: Bearer <SANDBOX_RUNNER_TOKEN>` and a
  body of `workspace_id` plus one validated strategy request.

The runner enforces active runs per workspace, accepted runs per workspace
per minute and active runs across all workspaces. Denied requests return HTTP
429 without starting a container. Every started, denied, completed and failed
run creates a `SandboxRunRecord` and a workspace audit event.

Workers and the web app use `RunnerServiceSandboxRunner` when
`SANDBOX_RUNNER_URL` is set. Without it, local development uses
`DockerSandboxRunner` directly. Runner 429 responses map to
`StrategyConcurrencyError`, so paper links retry the bar safely.

## Consequences

The worker, backend and frontend containers have no Docker access. The runner
is the only trusted infrastructure component with the socket. It becomes a
required internal service for Compose, and `SANDBOX_RUNNER_TOKEN` must be set.
The existing `SandboxSlot` limit still guards workspace runs in the worker.
