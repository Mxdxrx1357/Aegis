# ADR 0010: Strategy Runner Contract and Input/Output Checks

## Status

Accepted (milestone 5).

## Context

ADR 0007 decided that strategy code runs in a short-lived Docker container.
The container needs a clear contract with the backend: what goes in, what
comes out, and what happens when either side is wrong. Bad data must not
enter the sandbox, and bad or oversized output must not reach a backtest.
Tests must run without Docker and without executing user code.

## Decision

1. **One runner interface.**
   - `apps.strategies.runner.StrategyRunner` is a protocol with one method:
     `run(request: StrategyRunRequest) -> StrategyRunResult`.
   - `StrategyRunRequest` holds `code` (str), `prices` (list of float) and
     `parameters` (dict). `StrategyRunResult` holds `signals` (list of int).
   - `run_strategy_version(version=..., prices=..., runner=..., parameters=None)`
     is the service entry point. It merges `version.parameters` with caller
     overrides, validates the request, then calls `runner.run`.
   - Runners do not read or write the database and do not start transactions.

2. **Input checks (`StrategyInputError`), before the runner is called.**
   - `code`: non-empty string after stripping.
   - `prices`: non-empty list or tuple of numbers. Booleans, strings, NaN,
     infinity and values of zero or less are rejected. Values become `float`.
   - `parameters`: a JSON object with string keys and only JSON values
     (object, array, string, finite number, boolean, null). The runner encodes
     it with `allow_nan=False`.
   - Caller parameters must be a mapping. They override keys from
     `version.parameters`; other keys are kept.
   - `DockerSandboxRunner` and `FakeStrategyRunner` re-check a request passed
     directly to `run`, so a runner never sends unchecked input to the
     sandbox.

3. **Output checks (`StrategyOutputError`), after JSON parsing.**
   - The parsed output must be a JSON object with exactly one key,
     `signals`. Extra keys are rejected so the contract stays explicit.
   - `signals` must be a list with the same length as `prices`.
   - Each entry must be an integer, not a boolean, and must be -1 (short),
     0 (flat) or 1 (long).
   - The strategy entry point inside the sandbox image is
     `generate_signals(prices, parameters)`. The image harness is a later
     task; it must produce the output above.

4. **Sandbox runner (`DockerSandboxRunner`).**
   - One `docker run --rm --interactive` call per run with the flags from
     ADR 0007: `--network none`, `--read-only`, a small `/tmp` tmpfs,
     non-root user `65534:65534`, `--memory 256m`, `--cpus 1`,
     `--pids-limit 64`, `--log-driver none`, and no host volume mounts.
   - Request JSON goes to stdin. Stdout must be JSON matching the output
     checks. The image name and docker command are constructor options, so a
     local image or Podman can be substituted.
   - A wall-clock timeout (default 10 seconds) and a stdout size cap
     (default 1,000,000 bytes) protect the worker.
   - Failures raise `StrategySandboxError`: Docker missing, timeout,
     non-zero exit code, oversized stdout, invalid UTF-8 or invalid JSON.
     A non-zero exit message includes a stderr excerpt capped at 500
     characters. Output schema errors stay `StrategyOutputError`.

5. **Errors share one base class.**
   - `StrategyRunnerError` is the base for `StrategyInputError`,
     `StrategyOutputError` and `StrategySandboxError`. An API can map input
     errors to 400 and sandbox errors to a server error without catching
     broad exceptions.

6. **Fake runner for tests.**
   - `FakeStrategyRunner` never executes code. It records each request and
     returns configured signals, or one 0 per price when none are set. It
     still runs the input and output checks, so tests can produce output
     errors.

## Consequences

- Backtesting and paper trading call `run_strategy_version` with any runner
  and do not depend on Docker in unit tests.
- The sandbox image and its harness must accept the stdin JSON and print the
  stdout JSON described here. An opt-in integration test with Docker is a
  later task.
- Signals are target positions per bar, not orders. Turning signals into
  orders and fills belongs to backtesting and paper trading.
- Killing the docker CLI on timeout is not the same as proving the container
  stopped. Container cleanup on timeout is a later hardening task.
