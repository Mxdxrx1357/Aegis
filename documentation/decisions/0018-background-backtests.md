# ADR 0018: Background Backtests

## Status

Accepted.

## Context

ADR 0013 ran backtests synchronously inside the web request. A backtest calls
the Docker sandbox and simulates up to 5000 candles. A slow run can hit a web
request timeout and occupies a web worker. The backtest model already had
pending and running statuses, so it can support a worker without a schema
change.

## Decision

1. **Submission.**
   - `POST /api/v1/workspaces/{workspace_id}/backtests/` validates the request
     with the same field checks as before, including the 2 to 5000 candle
     range check.
   - The API stores a `BacktestRun` with status `pending`, sends the run id to
     the Celery task `apps.backtesting.tasks.run_backtest_task` and returns
     202 with the run detail.
   - If Celery cannot accept the task, the run is stored as `failed` with
     `Could not queue the backtest. Try again later.` and the API returns 503.

2. **Execution.**
   - One task calls `execute_backtest_run`. It claims the run by changing
     `pending` to `running` only when the run is still pending. A second task
     for the same run does nothing.
   - The task loads the stored run inputs, loads candles, calls the runner
     through `run_strategy_version` and stores metrics, equity curve and
     trades.
   - Input, concurrency and sandbox failures store a failed run with a safe
     message and no strategy internals. Unexpected failures store
     `The backtest failed.` and write the traceback to logs only.
   - Completed and failed runs are final. Re-running a backtest creates a new
     run.

3. **API reads and UI.**
   - Existing `GET` list and detail endpoints return `pending` and `running`
     runs. There are no new endpoints.
   - The backtests page polls the list and selected run every 2 seconds while
     any run is pending or running.

## Consequences

- Backtests need a running Celery worker, like automatic paper trading and
  market data sync.
- The HTTP response no longer contains the final metrics. Clients poll the run
  until its status is final.
- Input checks still run before the task is queued, so bad requests fail fast
  with 400 and do not create a run.
- No model or migration change is needed. The existing status constraint and
  indexes stay valid.
