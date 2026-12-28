# 0060 - Paper drawdown monitoring and drawdown safety pauses

## Status

Accepted (M5 · Enforce risk and portfolio integrity).

## Context

Paper accounts could cap the value of a single order, the value of a position
per instrument and the equity lost since UTC day start, and workspace
portfolio limits covered exposure and daily loss. None of these looked at how
far equity had fallen from its high-water mark, so a slow string of losses
spread over several days could keep trading as long as no single day breached
its limit.

Phase 6 lists drawdown monitoring and strategy suspension as risk controls,
and the existing safety-pause machinery already paused accounts on daily-loss
breaches with automatic resume.

## Decision

1. **Account drawdown limit.** `PaperAccount` gains an optional
   `max_drawdown_pct` (decimal percent, greater than 0 and at most 100,
   empty means no limit) with check constraint
   `paper_account_valid_max_drawdown_pct`. Account creation, cloning and the
   risk-limits update accept it, and the account serializer returns it. The
   limit is per account; there is no workspace-level drawdown limit.

2. **Flow-adjusted high-water mark.** `PaperAccount.peak_equity` stores the
   high-water mark of flow-adjusted equity, initialised to the initial cash
   when an account is created or reset. `account_drawdown(account, now)`
   takes the highest of the stored peak, every daily equity snapshot with
   manual cash adjustments (`adjustment` ledger entries) up to the
   snapshot's timestamp subtracted, and the live equity with adjustments up
   to `now` subtracted. Deposits and withdrawals therefore neither raise the
   peak nor count as drawdown. When a snapshot or the live equity sets a new
   peak, the stored peak is advanced. Drawdown is the drop from the peak
   divided by the peak; `drawdown_pct` is that fraction in percent rounded
   to four decimal places, and the limit is reached when `drawdown_pct` is
   at least `max_drawdown_pct`.

3. **Risk gate.** `account_risk_limit_errors` and
   `check_account_risk_limits` accept `drawdown_reached`. When the order
   increases exposure and the limit is reached they add the account reason
   `drawdown`: "Drawdown limit reached. New risk is blocked until the
   drawdown recovers." Orders that only reduce or close a position still
   pass, matching the daily-loss rule. The risk-decision context adds
   `peak_equity`, `drawdown_pct`, `drawdown_limit_reached` and
   `limits.max_drawdown_pct`.

4. **Drawdown safety pause.** `evaluate_paper_safety_pauses` raises
   `ACCOUNT_DRAWDOWN_REASON` ("Account drawdown limit reached.") when an
   account breaches its drawdown limit, after checking daily loss. The pause
   uses the existing automatic account pause: an audit event, a safety-pause
   alert and suspended strategy links. A drawdown pause auto-resumes once the
   drawdown recovers, the limit is raised or removed, or a new UTC day or
   cash movement brings the account back below the limit. When an account
   already auto-paused for one auto-resumable reason breaches another, the
   pause reason, audit event and alert are updated to the new reason.
   Backtest-drift pauses and manual kill switches keep their existing
   behaviour.

5. **Account detail.** `GET .../paper/accounts/{account_id}/` adds
   `peak_equity`, `drawdown_pct` and `drawdown_limit_reached`.

## Consequences

- A drawdown breach blocks new risk on the account and pauses its automatic
  strategy links until the breach clears, even when no daily or order limit
  is configured.
- The high-water mark is captured whenever the account is evaluated: safety
  pause sweeps, risk checks, order flows and account detail reads. A spike
  and full recovery that happens entirely between two evaluations is not
  recorded as a peak.
- Existing accounts get their peak from the initial cash, historical daily
  snapshots and current equity; no backfill is needed because
  `peak_equity` starts empty and is treated as the initial cash.
- Manual cash adjustments are excluded from both the peak and the current
  value, so funding an account does not hide a drawdown and withdrawing
  cash does not create one.
- The web UI does not yet edit `max_drawdown_pct`; it is available through
  the API and account detail payload.
