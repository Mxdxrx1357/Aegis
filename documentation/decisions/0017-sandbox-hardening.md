# ADR 0017: Strategy Sandbox Hardening

## Status

Accepted.

## Context

ADR 0007 and ADR 0010 define the Docker sandbox runner. It already uses no
network, a read-only root, a tmpfs for `/tmp`, a non-root user and memory, CPU,
process and time limits. The follow-up review asked for stronger default
hardening: drop all Linux capabilities, block privilege escalation, apply a
seccomp profile, pin the base image and cap concurrent runs per workspace.

## Decision

1. **Container flags.**
   - Add `--cap-drop ALL` so the container keeps no Linux capabilities.
   - Add `--security-opt no-new-privileges` so a process cannot gain
     privileges through set-user-ID or set-group-ID programs.
   - Add `--security-opt seccomp=<profile>` with the profile in
     `infrastructure/docker/sandbox/seccomp.json`. The default action returns
     an error. The allow list covers the Python runtime and basic file and
     process calls. Network, mount, module, tracing and administration calls
     are denied. The runner takes an optional profile path and fails fast when
     the file is missing.

2. **Pinned base image.**
   - The sandbox `Dockerfile` pins `python:3.12-slim` by its SHA-256 digest.
     Builds use those exact layers until the digest is changed on purpose.

3. **Per-workspace concurrency limit.**
   - `SandboxSlot` records one active sandbox run for a workspace. The table
     is shared by web and worker processes, so the limit works across
     processes and hosts that use the same database.
   - `sandbox_run_slot` locks the workspace row, removes expired slots, counts
     active slots and rejects the run when the count reaches
     `SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE` (default 2). A successful
     claim is deleted when the run ends. Slots expire after
     `SANDBOX_SLOT_TTL_SECONDS` (default 120) so a crashed worker cannot block
     a workspace forever.
   - `run_strategy_version` takes a slot before it calls the runner. This
     covers the strategy run endpoint, backtests and automatic paper trading.
   - A full workspace raises `StrategyConcurrencyError`. The strategy run and
     backtest endpoints return 429 with a clear detail. A backtest stores a
     failed run. A paper strategy link stores the error in `last_error` and
     places no order.

## Consequences

- The sandbox image must be rebuilt after changing the seccomp profile, and
  the digest in the `Dockerfile` must be changed on purpose for a base image
  update.
- The concurrency limit needs a database write per sandbox run. That cost is
  small compared with starting a container.
- Tests use fake runners and database slots. The opt-in Docker test checks
  that the real container starts and runs with the new flags and profile.
