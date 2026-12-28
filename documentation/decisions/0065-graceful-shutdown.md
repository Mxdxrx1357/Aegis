# 0065 - Graceful shutdown and idempotent restart behaviour

## Status

Accepted (M6 - Real-time orchestration).

## Context

Docker Compose stops a container with SIGTERM, waits 10 seconds by default
and then sends SIGKILL. Before this decision the long-running Aegis processes
did not handle SIGTERM cleanly:

- `run_realtime_paper_stream` only caught `KeyboardInterrupt`. SIGTERM ended the
  process without cancelling the supervisor or closing the websocket.
- `run_sandbox_runner` served with `ThreadingHTTPServer`, whose request
  threads are daemons. An in-flight sandbox run was dropped when the process
  stopped, and nothing stopped accepting new requests on SIGTERM.
- Celery workers do a warm shutdown on SIGTERM (they finish the task they are
  running), but the default prefetch multiplier reserves several queued tasks
  per worker process, and Docker's 10 second grace could SIGKILL a worker
  that was still finishing a long task.

Idempotent event processing was already built in earlier milestones and is
relied on during shutdown and restart:

- Candle ingestion is idempotent per instrument, timeframe and timestamp, and
  the `candles_ingested` signal fires only for newly inserted candles.
- Each paper strategy link claims one bar at a time with
  `processing_candle_at` / `processing_started_at`, and a paper order is unique
  per source link and source candle. A repeated delivery, a stale claim after
  a crash and a replay therefore never place a second order; the catch-up
  task retries bars left behind.
- Tests cover duplicate candle processing (`test_paper_concurrency`), restart
  and crash recovery (`test_paper_reconciliation`), stale claims and failed
  bars (`test_paper_risk_and_reliability`) and replayed kline messages
  (`test_realtime_replay`).

## Decision

1. **Shutdown helpers** in `config/lifecycle.py`:
   - `run_until_stopped(coro)` installs SIGINT/SIGTERM handlers, awaits the
     coroutine and, on a stop signal, cancels the task and waits for its
     `finally` blocks before returning `None`. Previous handlers are restored.
     Cancellation from anywhere else is re-raised.
   - `install_stop_handlers(stop)` runs `stop` in a short-lived thread so a
     signal handler can wait for the main thread (for example
     `HTTPServer.shutdown`). `restore_stop_handlers` undoes it.

2. **Real-time stream.** `run_realtime_paper_stream` runs the stream supervisor
   inside `run_until_stopped`. On SIGTERM or SIGINT the supervisor task is
   cancelled, the websocket context closes and the command prints
   `Stopped real-time paper trading stream.` and exits 0.

3. **Sandbox runner.** The runner serves with `GracefulThreadingHTTPServer`,
   a `ThreadingHTTPServer` with non-daemon request threads. On SIGTERM or
   SIGINT `serve` calls `server.shutdown()` from a helper thread, which stops
   accepting connections; `server_close()` then closes the listener and joins
   accepted requests so in-flight sandbox runs finish and return their
   response. Compose gives the runner 45 seconds (default sandbox run timeout
   is 30 seconds).

4. **Celery workers.** Workers keep Celery's warm shutdown on SIGTERM.
   `CELERY_WORKER_PREFETCH_MULTIPLIER` (environment variable, default 1) makes
   each worker process reserve one task at a time, so a stopping worker leaves
   queued work for other workers. The three production workers get a 60
   second stop grace period. Late acknowledgements are not enabled: the
   existing claim, unique-order and catch-up mechanisms already handle
   redelivery, and changing acknowledgement semantics for every task is a
   separate decision.

5. **Compose grace periods.** `runner` 45s, `realtime` 20s, and
   `worker` / `worker-backtests` / `worker-maintenance` 60s. Docker still
   sends SIGKILL after the grace period, so shutdown is graceful within a
   bounded time rather than unbounded.

## Consequences

- A stack restart closes the market-data websocket cleanly and does not drop
  an accepted sandbox run unless it outruns the grace period.
- Work longer than its grace period is still killed. A periodic job killed
  mid-run is marked `abandoned` by the scheduled job maintenance task and
  retried on the next tick; a paper bar whose worker died is recovered by the
  link catch-up task; duplicates never create a second order.
- The sandbox runner process exits only after accepted requests finish or
  Docker kills it at the end of the grace period.
- `backend/tests/test_lifecycle.py` covers signal cancellation and cleanup,
  handler installation, the real-time command stop message, in-flight runner
  requests during close, the prefetch setting and the Compose grace periods.
