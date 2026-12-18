# ADR 0020: Reliable Automatic Paper Trading

## Status

Accepted.

## Context

ADR 0016 claimed a candle before running the sandbox and advanced
`last_candle_at` even when the run failed. A failed bar was lost. If the
Celery worker or broker was down when a candle arrived, the queued task could
be lost and the link skipped that candle. A worker crash after placing an order
could also duplicate the order on a later run.

## Decision

1. **Claim and processing marker.**
   - A link claims a bar under a row lock by setting `processing_candle_at`
     and `processing_started_at`. A second worker skips a bar with an active
     claim.
   - A claim older than 5 minutes (`PROCESSING_STALE_AFTER`) is treated as a
     crashed worker and can be claimed again.
   - `last_candle_at` moves forward only after the bar succeeds or is skipped
     by policy.

2. **Retry policy for failed bars.**
   - A sandbox or output failure keeps the bar pending and increments
     `retry_count`. After 3 attempts (`MAX_CANDLE_ATTEMPTS`) the bar is skipped
     and `last_candle_at` moves forward with the generic error. This stops a
     poison bar from blocking the link forever.
   - A sandbox concurrency error keeps the bar pending without incrementing
     `retry_count`. A later run tries again when a sandbox slot is free.
   - A strategy input error is deterministic. It is recorded in `last_error`
     and the bar is skipped.
   - A successful run clears `retry_count` and `last_error`.

3. **No duplicate orders.**
   - `PaperOrder` stores optional `source_link` and `source_candle_at`. A
     partial unique constraint on `(source_link, source_candle_at)` allows one
     automatic order per link and candle.
   - Before the sandbox run, the link checks for an existing order for that
     link and candle. If it exists, the worker only advances the link. This
     recovers a crash after the order commit and before the link update.
   - If two workers race, the unique constraint rejects the second order and
     the link advances without a duplicate.

4. **Catch up missed candles.**
   - `process_new_candles` runs every stored candle after `last_candle_at` up
     to the newest timestamp it received, in order. A gap between the last
     processed bar and the new bar is filled.
   - Celery Beat runs `apps.paper_trading.tasks.catch_up_paper_strategy_links`
     every minute. It scans active links in unpaused workspaces and processes
     their missed bars. A broker outage at ingestion time is recovered by this
     task.
   - One link processes at most 100 bars per run
     (`MAX_CATCH_UP_CANDLES`). Later runs continue the catch-up.
   - Processing stops at the first bar that is still pending or retryable, so
     later bars do not trade ahead of an earlier failed bar.
   - A new link, a reactivated link and a workspace resumed from the kill
     switch start at the newest stored candle. Old or paused candles are not
     traded.

## Consequences

- Failed bars retry on the next new candle or within about one minute from
  Beat.
- A repeated or duplicate task never places a second order for the same link
  and candle.
- Catch-up needs a running Celery worker and Beat process, like the other
  scheduled paper trading tasks.
- Tests in `tests/test_paper_risk_and_reliability.py` cover retries, skip at
  the attempt limit, concurrency retry, idempotent orders, stale claims and
  catch-up order.
