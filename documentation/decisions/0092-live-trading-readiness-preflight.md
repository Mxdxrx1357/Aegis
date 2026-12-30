# 0092 - Read-only live-trading readiness preflight

## Status

Accepted (Phase 12 follow-up - live trading operations).

## Context

The deployment stays paper-only by default (`AEGIS_ALLOW_LIVE_TRADING=false`),
and a live broker connection already has a per-connection
`live_promotion_checklist` / `live_link_readiness` endpoint. Operators had no
single server-side check to run before turning the flag on, and a checklist
only inspected whether `encrypted_credentials` was non-empty rather than
whether it still decrypted with the active key. Real-money trading cannot be
enabled or rehearsed in CI or on a developer machine without broker
credentials and explicit approval, so the locally testable part is a thorough
read-only preflight.

## Decision

- **Preflight module.** `backend/apps/brokers/preflight.py` exposes
  `run_live_trading_preflight()`. It performs no writes, makes no broker or
  network calls and never returns credential values. Server checks cover
  `AEGIS_ALLOW_LIVE_TRADING=true`, `AEGIS_BROKER_LIVE_DRY_RUN=false`, an
  explicit `AEGIS_BROKER_ENCRYPTION_KEY` or `AEGIS_BROKER_ENCRYPTION_KEYS`
  (not the Django secret-key fallback), `AEGIS_BROKER_REQUIRE_LIVE_APPROVAL`
  and `AEGIS_STRATEGY_REQUIRE_LIVE_APPROVAL`. Non-blocking warnings flag
  missing server-side risk backstops and a SQLite database.
- **Connection checks.** Every `mode=live` broker connection is run through
  `live_promotion_checklist` plus a `credentials_decryptable` check (a
  boolean from `decrypt_credentials`). The report includes failed check keys
  per connection but no tokens.
- **Readiness rule.** `ready` is true only when every server check passes,
  at least one live connection exists and every live connection passes. The
  default paper-only server is therefore reported as not ready with
  `paper_only: true`.
- **Command.** `python manage.py live_trading_preflight` prints the report,
  with `--json` for machine-readable output and `--strict` to exit non-zero
  when not ready. Tests use fake simulated connections, never real broker
  credentials, and cover ready/unready connections, key mismatch, dry run and
  approval-setting blockers, credential redaction and strict exit status.
- **Documentation.** The README, deployment guide and compliance checklist
  require archiving the preflight output before enabling the live flag and
  after broker, key or limit changes.

## Consequences

- Operators have a safe preflight that can run in production or staging
  without side effects or secret exposure; CI tests prove the checks with
  simulated data.
- Actually enabling real-money trading still requires the user's broker
  accounts and credentials, the compliance review sign-off, and explicitly
  setting `AEGIS_ALLOW_LIVE_TRADING=true`; nothing in this change relaxes the
  paper-only default or the two-person approval gates.