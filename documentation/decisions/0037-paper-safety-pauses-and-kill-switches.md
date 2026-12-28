# 0037 — Paper safety pauses and kill switches

> Amended by ADR 0047: daily-loss, data-quality and repeated-failure pauses
> now auto-resume once their cause clears. The "does not auto-resume at
> midnight" consequence below is superseded.

## Context

The workspace kill switch paused all automatic links, and daily loss limits
blocked new risk orders. There was no per-account kill switch and no automatic
pause for a loss breach, bad market data or repeated sandbox failures.

## Decision

Add manual and automatic pause state to paper accounts and links.

`PaperAccount` gets:

- `trading_paused`, `paused_at` and `paused_by` for the manual account kill
  switch,
- `auto_paused`, `auto_pause_reason` and `auto_paused_at` for safety pauses.

`PaperStrategyLink` gets `auto_paused`, `auto_pause_reason` and
`auto_paused_at`. Its existing `is_active` flag stays the manual link control.

Safety rules:

- Daily loss: `evaluate_paper_safety_pauses` pauses an account when its own
  daily loss limit or the workspace daily loss limit is reached. The alert
  source is the account.
- Stale or bad data: when recent candle quality is not `ok`, the active link
  is paused with a data-quality reason. The alert source is the link.
- Repeated runner failures: after the existing `MAX_CANDLE_ATTEMPTS` failures
  on a bar, the link is paused instead of only skipping the bar.

Paused accounts and links are skipped by real-time processing and catch-up.
Orders that increase risk are blocked while an account is paused; orders that
reduce or close a position still pass. Manual resume clears the pause state
and moves active links to the newest stored candle so the pause window is not
traded. Resuming an auto-paused link through `PATCH .../strategies/{link_id}/`
with `is_active: true` clears the automatic pause and resolves its alert.

`POST /api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/control/`
sets the account kill switch. `GET` reads the pause state. Every pause and
resume writes an audit event. A Celery Beat task evaluates safety pauses every
minute.

## Consequences

A failed strategy or account stops itself instead of waiting for a user to
notice. A daily-loss safety pause stays active until the user clears it or
changes the limit; it does not auto-resume at midnight. Operators see the
reason on `/paper` and in the safety pause alert.
