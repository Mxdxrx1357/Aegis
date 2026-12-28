# 0047 — Paper safety pause auto-resume

## Context

ADR 0037 added automatic safety pauses but no way out of them: a paper account
paused by a daily loss breach stayed paused at midnight and after the limit was
raised or removed, a link paused by stale data stayed paused after market data
recovered, and a link paused by repeated sandbox failures stayed paused until
someone noticed. Only a manual resume cleared them.

## Decision

`evaluate_paper_safety_pauses`, already scheduled every minute, now also
resumes pauses whose cause has cleared.

- **Daily loss (accounts):** an account auto-paused with the account or
  workspace daily-loss reason resumes when the daily-loss check no longer
  breaches. That happens on the next UTC day or when the limit is raised or
  removed. The check uses the same precedence as the pause (workspace limit
  first, then account limit).
- **Data quality (links):** a link auto-paused with the data-quality reason
  resumes when `paper_data_quality_error` returns no error, its account is not
  paused and the workspace kill switch is off.
- **Repeated runner failures (links):** a link auto-paused after repeated
  sandbox failures resumes after `PAPER_FAILURE_PAUSE_COOLDOWN_MINUTES`
  (default `60`), provided market data is healthy. Setting it to `0` keeps such
  links paused until manual resume.
- **Backtest drift (links):** pauses stay manual.
- **Manual kill switches:** the workspace kill switch and the account kill
  switch are never cleared automatically; they also hold any auto-resume while
  active.

Auto-resume mirrors manual resume: it clears the automatic pause fields, moves
the active link (or the links of the resumed account) to the newest stored
candle, clears processing, retry and error state, resolves the safety-pause
alert for that source and writes an audit event
(`paper_account.auto_resumed` or `paper_strategy_link.auto_resumed`).

## Consequences

This partially supersedes ADR 0037: a daily-loss pause does auto-resume at
midnight (or when the limit is raised or removed) instead of waiting for an
operator, and transient data-quality or sandbox failures recover on their own.
Operators still see every pause and resume in the audit log and alerts.
Drift pauses and manual kill switches remain explicit operator decisions.
