# ADR 0046: Desktop Strategy Execution

## Status

Accepted.

## Context

The desktop app must run strategy code for backtests and automatic strategy
links. The web stack runs strategy code in a hardened Docker container or in a
dedicated runner service. The desktop app cannot assume Docker Desktop or a
separate runner, because the goal is a low-setup Windows installer.

## Decision

1. Add `LocalProcessSandboxRunner` in `apps.strategies.local_sandbox`. It runs
   the same `harness.py` used by the Docker image in a child process of the
   bundled `aegis-backend.exe` (flag `--aegis-sandbox-harness`) or of the
   current Python in development.
2. The child process gets a minimal environment, a temporary working folder, a
   15 second timeout and a 1 MB output limit. The same request and output
   checks run as for the Docker runner.
3. `SANDBOX_LOCAL_MODE` (`AEGIS_SANDBOX_LOCAL`) selects this runner. The
   packaged desktop backend sets it by default. `SANDBOX_RUNNER_URL` still
   takes priority, so a user can point the desktop app at an external runner.
4. When the app is frozen, `harness.py` is bundled as a PyInstaller data file.
5. The runner health API reports mode `local`, and the operations page shows
   "Desktop runner".

## Consequences

- Strategy code is running on the user's machine in a separate process. It
  does not get Docker's kernel isolation, read-only filesystem or network
  block. The user authors the strategy code, and the app is single-user.
- Users who need stronger isolation can set `SANDBOX_RUNNER_URL`.
- The desktop app can run backtests and automatic strategy links with no
  Docker install.
