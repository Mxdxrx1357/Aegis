# Project Aegis - Threat model

## 1. Purpose and scope

This document describes what Aegis protects, who might attack it, where the
trust boundaries are, and which controls already exist. It is the starting
point for Phase 11 (reliability, security and disaster recovery) and is meant
to be updated whenever a trust boundary or a control changes.

In scope:

- The Django API and web process, the Next.js dashboard, the Celery workers,
  Celery Beat and the sandbox runner service.
- PostgreSQL, Redis (Celery broker and pub/sub) and the outbound integrations
  Aegis talks to: market-data providers, SMTP, broker APIs and Stripe.
- Operators running the production Compose stack, backups and the host.

Out of scope (owned by the deployment, not by this repository): the cloud or
host provider, network firewalls, TLS termination, the physical security of
the machines, the broker's and exchange's own security, and the truth of data
those providers return. Deployers must cover those layers separately; see
`documentation/deployment.md`.

## 2. System overview

```
            untrusted internet
   +---------------------------------+
   | browser | API token clients | SSO |
   +----------------+----------------+
                    | HTTPS (TLS terminated by the proxy in Compose)
                    v
   +-------------------------------+      +-------------------------+
   |  web process (Django + DRF)   |<---->| PostgreSQL              |
   |  sessions, CSRF, throttles    |      | workspaces, orders,     |
   |  serves the built dashboard   |      | encrypted broker creds  |
   +-------+---------------+-------+      +-------------------------+
           |               |
           | Celery tasks  | HTTP to the runner service (Bearer token)
           v               v
   +---------------+  +-----------------------------+
   | Redis broker  |  | runner service              |
   | + pub/sub     |  | mounts the Docker socket    |
   +-------+-------+  +--------------+--------------+
           |                         | docker run --network none,
           v                         | read-only, nobody, limits
   +---------------+                 v
   | Celery worker |        +-------------------+
   | + Beat        |        | strategy sandbox  |
   +-------+-------+        | (untrusted code)  |
           |                +-------------------+
           v
   outbound: broker APIs, market data, SMTP, Stripe, alert webhooks
```

## 3. Assets

| Asset | Why it matters | Where it lives |
| --- | --- | --- |
| User accounts, sessions and passwords | Account takeover leads to workspace and trading access | `accounts` tables, session cookie |
| Workspace data (strategies, backtests, paper accounts, orders, ledger, alerts) | Private trading research and simulated money state | PostgreSQL |
| Broker credentials (API keys and secrets) | Could move real money if stolen | PostgreSQL, encrypted with MultiFernet |
| Live-trading capability | Real orders at a real broker | `AEGIS_ALLOW_LIVE_TRADING`, live approval rows |
| API tokens, invitations and public share links | Bearer access to workspace data or public reports | Hashed in PostgreSQL |
| Audit log | Who did what, needed for investigation and compliance | `AuditLog` table, export API |
| Backups | Full copy of the database, including encrypted credentials and password hashes | Operator-controlled files |
| Runner token and Docker socket | The runner can start containers on its host | Environment, runner container |
| Service secrets (`DJANGO_SECRET_KEY`, database and SMTP passwords, Stripe keys) | Forge sessions, read the database, send mail as the domain | Environment / Compose secrets |
| Hosted strategy code | Untrusted Python supplied by users | Strategies table, sandbox at run time |

## 4. Actors

| Actor | Trust | Goal / capability |
| --- | --- | --- |
| Anonymous internet user | None | Break in, scrape public share links, abuse signup or password reset |
| Registered user, not a member of a workspace | None for that workspace | Read or change another tenant's data |
| Workspace viewer / member | Limited | Escalate to owner, change data they may only read |
| Workspace owner or admin | Trusted inside the tenant | Misuse live trading, exfiltrate data, remove other owners |
| Malicious strategy author | None | Escape the sandbox, reach the network, database, filesystem or other runs |
| Holder of a stolen API token, invitation, share link or session cookie | Partial | Replay access until expiry or revocation |
| Compromised broker, data provider or webhook target | Untrusted input | Feed malicious data or responses back into Aegis |
| Operator / deployer | Trusted | Misconfigure the stack, leak backups or secrets, skip preflight |
| Supply-chain attacker | Untrusted | Inject a malicious dependency, base image or GitHub Action |

## 5. Trust boundaries

| Boundary | Crossing | Controls |
| --- | --- | --- |
| Internet -> web process | HTTP requests | HTTPS redirect and secure cookies when `DJANGO_DEBUG=false`; `DJANGO_ALLOWED_HOSTS` without wildcard; CSRF cookies and trusted origins; session idle timeout and user-agent binding; DRF throttles |
| Web process -> runner service | Sandbox run request | Shared `SANDBOX_RUNNER_TOKEN` sent as a Bearer token; only the runner container mounts the Docker socket; other services have no socket access |
| Runner -> sandbox container | User strategy code and data | Docker flags in `DockerStrategySandbox.build_command()` (see T-08) |
| Web process -> PostgreSQL / Redis | Application traffic | Compose private network; credentials from environment; Redis is not published in production Compose |
| Aegis -> external services | Broker, market data, SMTP, Stripe, alert webhooks | Operator-configured endpoints and credentials; Stripe webhook signature check; credentials encrypted at rest |
| Operator -> production stack | Deploy, backup, restore, rotate | `production_preflight`, `backup_database`, `verify_backup`, `restore_drill`, `rotate_secrets` |
| Browser -> dashboard | Static assets and API calls | Same-origin by default; session or API token authentication |

## 6. Threat register

Each entry lists the threat, the controls that exist today (with references)
and the residual risk that remains. Numbering is stable so later changes can
refer to a specific threat.

### 6.1 Identity, sessions and access (spoofing, elevation)

**T-01 Credential stuffing and password guessing.**
Throttles cap login attempts per IP (`AUTH_LOGIN_IP_RATE`, default 10/min) and
per email (`AUTH_LOGIN_EMAIL_RATE`, default 5/min); signup allows 10/hour and
password reset 5/hour. Passwords use Django's default hasher. Password reset
tokens are single-use and expire. *Residual:* throttles are per-process cache
counters, so several web workers multiply the effective limit; the deployment
guide's HTTPS reverse proxy section shows shared per-IP proxy limits for
internet-facing deployments. Optional TOTP
two-factor (`TwoFactorChallenge`, setup/enable/disable/login views) and
workspace SSO (Google, Microsoft, generic OIDC) reduce the chance a stolen
password is enough.

**T-02 Session theft or replay.**
Session and CSRF cookies are `Secure` when `DJANGO_DEBUG=false`, idle sessions
end after `AEGIS_SESSION_IDLE_TIMEOUT_MINUTES` (default 30) and the session is
bound to the browser user-agent by default (`AEGIS_SESSION_BIND_USER_AGENT`).
IP binding exists (`AEGIS_SESSION_BIND_IP`) but is off by default because
mobile networks change addresses. *Residual:* a stolen cookie replayed from the
same user-agent before idle expiry is accepted; HTTPS everywhere and short idle
timeouts are the main defence.

**T-03 Cross-site request forgery.**
Django CSRF middleware protects cookie-authenticated unsafe requests; trusted
origins come from `DJANGO_CSRF_TRUSTED_ORIGINS` and preflight requires HTTPS
origins. API token and runner token authentication are not cookie based and are
not exposed to CSRF.

**T-04 Cross-tenant access (broken object-level authorization).**
Every workspace resource is filtered by the caller's workspace; roles are
owner, admin, member and viewer. `backend/tests/test_workspace_access_matrix.py`
walks the URL resolver and checks every workspace route and method: an outsider
gets 404 on all of them and a viewer gets 403 on every state-changing route
except the explicit read-only allowlist (`portfolio-simulate`,
`portfolio-optimize`, `check-code`, alert read/mark-read, and deleting one's
own comment). *Residual:* the matrix covers routes registered under
`/api/v1/workspaces/<id>/`; any future route outside that prefix needs its own
test. The matrix fails when a new route is added without classification, which
keeps this list honest.

**T-05 Privilege escalation inside a workspace.**
Owners and admins manage members; the API refuses to remove or demote the last
owner. Live trading needs a second owner or admin to approve (T-11). *Residual:*
an owner can still remove other members; that is intended tenant authority and
is recorded in the audit log.

**T-06 API token, invitation and share-link abuse.**
API tokens, invitations and share links are random secrets stored only as
SHA-256 hashes, so a database read does not yield usable tokens. API tokens
have an expiry, reminders, revocation and a per-minute rate limit
(`API_TOKEN_RATE_LIMIT_PER_MINUTE`, default 60). Public share links are
read-only, anonymous, become 410 when expired and 404 when revoked
(`backend/apps/workspaces/public_views.py`). *Residual:* a leaked raw token or
share link works until it expires or is revoked; there is no per-token IP
allowlist. Shared reports are visible to anyone with the URL by design.

**T-07 SSO and OIDC account confusion.**
Workspace SSO discovery maps an email domain to that workspace's provider and
the OIDC callback verifies the provider's response before signing the user in.
*Residual:* security depends on the identity provider's own configuration
(verified email claim, MFA there, tenant restrictions); the deployment guide
should only enable SSO for domains the workspace controls.

### 6.2 Strategy execution (tampering, information disclosure, DoS)

**T-08 Sandbox escape or resource abuse by strategy code.**
User Python runs only through `DockerStrategySandbox.build_command()`
(`backend/apps/strategies/sandbox.py`): `--rm`, `--network none`,
`--read-only`, tmpfs `/tmp` of 16 MB with `noexec,nosuid`, `--cap-drop ALL`,
`no-new-privileges`, a seccomp profile, `--user 65534:65534`, 256 MB memory,
1 CPU, 64 pids, `--log-driver none` and a wall-clock timeout, plus stdout and
stderr byte caps. The sandbox image (`infrastructure/docker/sandbox/Dockerfile`)
is pinned by digest, runs as nobody, and has no network tools, database driver
or project code; only `harness.py` is copied in. Without Docker or a configured
runner, run and backtest requests fail with a clear error instead of running
code in-process. *Residual:* a container escape or kernel bug in Docker or the
host kernel would cross this boundary; keep Docker and the host patched. The
runner container itself is privileged (it holds the Docker socket), so
compromise of the runner service is equivalent to host Docker access. Keep the
runner isolated from the web process and protect `SANDBOX_RUNNER_TOKEN`.

**T-09 Data exfiltration through run outputs.**
Run inputs are passed explicitly and outputs are size-capped and stored per
workspace. *Residual:* a strategy can return data it legitimately received as
input; do not pass secrets into the sandbox.

### 6.3 Live trading and broker credentials (tampering, repudiation)

**T-10 Broker credential theft.**
Credentials are encrypted at rest with MultiFernet
(`backend/apps/brokers/crypto.py`), using `BROKER_ENCRYPTION_KEY` (or
`SECRET_KEY`) with `BROKER_ENCRYPTION_KEYS` for rotation, and are never
returned by the API. Withdrawal or transfer permissions on submitted keys are
rejected. `rotate_broker_credentials` and `rotate_secrets` re-encrypt or
rotate keys. *Residual:* a database dump plus the key environment (for example
a backup and `.env` stored together) still decrypts credentials. Keep backups
encrypted and separate from the key material, and rotate keys after any
suspected exposure. The API exposes no endpoint that returns a decrypted secret.

**T-11 Unauthorized or accidental live orders.**
`AEGIS_ALLOW_LIVE_TRADING` defaults to false and is checked in the settings
value and again when creating live connections, placing live orders, evaluating
links and during approval; paper mode is the default. Live connections need a
request and an approval by a *different* workspace owner or admin
(`request_live_approval` / `approve_live_approval`), with the requester
blocked from approving their own request. A workspace-level live broker kill
switch blocks new orders and cancels open ones, and paper links keep working.
Broker orders use client order ids and deterministic keys so retries do not
send duplicates. The read-only `live_trading_preflight` command checks the
server gates and every live connection's promotion checklist, including
credential decryption, without printing secrets or changing data (ADR 0092).
*Residual:* anyone holding an owner/admin session in a
workspace with an approved live connection can still submit orders; the
two-person rule protects the transition to live, not every order afterwards.
The kill switch is the emergency stop.

**T-12 Broker or webhook spoofing.**
Stripe webhooks are verified with the signing secret before changing
subscription or billing state. Broker responses are validated before they
update orders and positions; reconciliation detects mismatches between local
state and the broker. *Residual:* alert webhook URLs are operator-configured
per workspace and Aegis makes outbound requests to them, so a compromised
owner or admin could point one at an internal address reachable from the web
or worker container (SSRF). Restrict egress from those containers at the
network layer where possible, and treat webhook configuration as trusted-tenant
input.

### 6.4 Market data and analytics (tampering, DoS)

**T-13 Poisoned or stale market data causing wrong decisions.**
Data quality checks raise incidents for gaps, stale feeds, price jumps and
similar anomalies; open incidents and their reasons are exported as
`aegis_market_quality_incidents_open`. A quality gate blocks paper fills on bad
or stale data. Paper accounts have risk limits, drawdown monitoring and
reconciliation (`reconcile_paper_account`), and `python manage.py
verify_integrity` reconciles every account in one read-only pass. The
scheduled reconciliation guard (`reconcile_paper_accounts`, every five
minutes, ADR 0076) checks active accounts against their orders, fills,
ledger and event journal and auto-pauses any mismatched account with an
audit event and a `safety_pause` alert; it resumes the account once the
data reconciles again. *Residual:*
quality rules are
heuristics; a plausible but wrong price series is not detected. Live trading
relies on the broker's prices for execution.

**T-14 Ingestion and backtest resource exhaustion.**
Candle reads are throttled (60/min), backtest submission 60/hour, Celery
queues are isolated per workload (default, backtests, maintenance), and
workers run with `CELERY_WORKER_PREFETCH_MULTIPLIER=1`. Sandbox runs have their
own CPU, memory and time limits. Backtest ranges are capped at
`MAX_BACKTEST_CANDLES` (5000 candles) for both the main timeframe and the
`signal_timeframe` range, checked when the run is created and again when the
worker loads candles; the simulation engine enforces the same cap. *Residual:*
a single workspace can still occupy worker capacity for a long backtest;
operator-level queue pause or killing the task is the recourse.

### 6.5 Operations, data at rest and recovery (repudiation, destruction)

**T-15 Audit log tampering or gaps.**
Important actions append to `AuditLog`, scoped per workspace, visible on
`/operations` and exportable as JSON or CSV; `prune_audit_logs` removes old
rows under operator control. Entries also form a per-workspace SHA-256 hash
chain (ADR 0072): each row carries its `sequence`, the previous entry's hash
and its own `entry_hash`, the chain head and pruned boundary live in
`AuditChainState`, and `python manage.py verify_audit_chain` reports
modified entries, broken links, sequence gaps, missing tail or prefix entries
and anchor mismatches. Model-level immutability and the admin's read-only view
remain as before. Alongside the audit log, the unified event journal
(ADR 0075) records market-data batches, strategy signals, risk decisions,
order lifecycle events, fills, ledger entries and account resets in one
append-only, ordered stream with deterministic ids and correlation ids;
`python manage.py replay_journal --verify` derives order and account state
from the journal and reports any difference from the stored paper tables.
*Residual:* an attacker who can write to both `AuditLog`
and `AuditChainState` can recompute a consistent chain; the chain detects
tampering unless the attacker also rebuilds it or holds a copy of the anchor
outside those tables. Signed exports remain a follow-up. The journal is
append-only at the model layer only and has no external anchor, so direct SQL
access can still rewrite rows.

**T-16 Backup loss, corruption or leakage.**
`backup_database` dumps application data to JSON, `verify_backup` checks that a
file is readable and contains at least the requested number of objects, and
`restore_drill` runs a restore exercise. `backup_database` writes to a sibling
temporary file and renames it into place only after the dump is flushed
(ADR 0073), so a failed write raises a command error, removes the temporary
file and leaves a previous backup intact instead of producing a truncated one.
*Residual:* the JSON dump contains
password hashes, encrypted broker credentials, audit rows and personal data and
is not encrypted by the command itself; store backups encrypted and access
controlled, and encrypt or delete them according to retention policy. Backups
are not automatically taken off-host.

**T-17 Secret leakage or weak production configuration.**
Secrets come from environment variables and example files contain only
placeholders. `production_preflight` refuses `DJANGO_DEBUG=true`, a missing or
short `DJANGO_SECRET_KEY`, a wildcard host, non-HTTPS CSRF origins, SQLite,
memory or localhost brokers, console email backends, an unset runner token and
example `change-me` values. Structured logs never add request bodies, headers,
passwords or settings, and no per-workspace label is put on metrics.
`/metrics/` and `/healthz/` are unauthenticated by design for scraping: they
expose aggregated operational numbers and liveness, not workspace data. Keep
`/metrics/` behind the proxy or an allowlist so outsiders cannot learn internal
topology, error counts and feed lag. Encryption keys for broker and workspace
secrets are rotated by prepending a new key and running
`rotate_broker_credentials` and `rotate_secrets`, daily Beat tasks alert on
credentials older than 90 days or still encrypted with an old key, and the
deployment guide's secrets management section describes keeping key material
separate from backups. *Residual:* a misconfigured proxy or world-readable
`.env` file defeats these checks; the preflight is a guard, not a seal. The
rotation commands rewrite every decryptable value on each run, and a leaked
`.env` together with a database backup still exposes stored broker
credentials until they are rotated at the provider.

**T-18 Denial of service through the web tier.**
`/healthz/` and readiness checks are cheap; throttles and timeouts bound slow
login, signup and read paths; Gunicorn and workers have graceful shutdown and
bounded connection handling. `scripts/load_smoke.py` measures read latency
under load, and `scripts/soak.py` polls the health, readiness and metrics
endpoints over a long window to surface failed checks and memory or thread
drift in the web process. *Residual:* there is no global WAF, request-body
cap or per-IP connection limit in this repository; the proxy or ingress must
provide them, and the deployment guide's HTTPS reverse proxy section gives a
starting configuration (shared per-IP rate limits, connection caps, body-size
caps and proxy timeouts). Long-running requests (exports, large candle reads)
are bounded by throttles.

**T-19 Dependency, image or CI supply chain compromise.**
The sandbox base image is pinned by digest, frontend dependencies are pinned in
`bun.lock`, Python dependencies use version ranges in `requirements.txt`
installed in CI, and workflows use pinned major versions of official actions.
CI runs `pip-audit -r ../requirements.txt` in a blocking `dependency-audit`
job; a local pip-audit run against the current requirements reported no known
vulnerabilities. `bun audit --audit-level=high` runs in a blocking
`frontend-audit` job; a local run against the current `bun.lock` reported
no vulnerabilities at any severity (75 packages). The `container-scan`
job builds the backend, runner and frontend images and scans them with Trivy (`aquasecurity/trivy-action` pinned to the
v0.36.0 commit) for fixable HIGH/CRITICAL OS and library vulnerabilities; any
finding fails the job. Local Trivy validation of the three images found
fixable Debian OS packages in the frontend runtime (`oven/bun:1-slim`) and
Go standard-library findings in the old `docker:27-cli` binary copied into
the runner, while the backend image was clean. The frontend runtime stage now
applies Debian security updates, and the runner copies `docker:29.10-cli`
pinned by digest; the rebuilt images scan clean locally. The same three checks
also run nightly in `.github/workflows/security-scan.yml` (04:23 UTC, see ADR
0074), so an advisory published against unchanged dependencies or base images
is caught within a day and opens or updates an issue labeled `security-scan`.
`.github/dependabot.yml` opens weekly update pull requests for the root
`requirements.txt`, the frontend and desktop Bun lockfiles, the Dockerfiles in
`infrastructure/docker` (including digest-pinned base images), the Compose
base images and GitHub Actions, so dependency and pin bumps do not depend on
someone noticing a scan result. *Residual:* a new advisory in either ecosystem
fails the audit jobs and needs a dependency bump. A base-image OS finding in
`container-scan` needs a base image bump or a dated ignore entry, not a
permanent suppression.

## 7. Accepted limitations

- Paper trading is simulated only; no real orders are placed in paper mode.
  Live trading is opt-in and requires two-person approval.
- Throttles use per-process counters. Shared throttling needs the proxy or a
  shared cache.
- The sandbox runner holds the Docker socket; isolating the runner is a host
  deployment responsibility.
- `/metrics/` and health endpoints are unauthenticated for scraping.
- The audit log is append-only at the model layer and tamper-evident through a
  per-workspace hash chain; pruning is an operator command. The unified event
  journal is append-only at the model layer and verified by deterministic
  replay; it has no retention command yet.
- Backups are plain JSON and are only as safe as the storage the operator
  chooses.
- The desktop packaging and local Docker defaults are for development, not for
  internet-facing production.

## 8. Review and follow-ups

Phase 11 tracked the controls that were still thin. No open follow-ups
remain; they are implemented and covered by CI or tests.

Done: `python manage.py verify_integrity` (ADR 0071) runs
`reconcile_paper_account` across every paper account after a restore, a crash
or a data migration. Audit-log tamper evidence (T-15) is covered by the
per-workspace hash chain and `python manage.py verify_audit_chain`
(ADR 0072). Long-duration endurance checking is covered by `scripts/soak.py`,
and key rotation commands and stale-secret alerts are covered by
`backend/tests/test_secret_rotation.py` and the deployment guide's secrets
management section. Shared proxy rate limits, connection caps, request-body
caps and timeouts for multi-worker deployments are documented in the
deployment guide's "HTTPS reverse proxy" section (T-01, T-18). The end-to-end
platform acceptance workflow (Phase 12) is covered by
`backend/tests/test_platform_acceptance.py`: adapter ingestion, independent
strategy links, risk blocking and recovery, worker interruption with stale bar
claims and expired job leases, duplicate suppression and reconstruction from
order events, the ledger, reconciliation and the audit hash chain. Journal
and order-path fault injection is covered by
`backend/tests/test_fault_injection_endurance.py` (ADR 0077): each
order-chain journal write fails in turn and the transaction must roll back
completely with one clean retry; a 36-bar endurance run drives a reference
environment and a fault-injected environment (two workspaces, accounts and
instruments) through sandbox, signal-journal, place-order, finish-link and
fill-journal faults and requires identical orders, fills, ledger, cash, risk
decisions and journal event counts bar for bar, with reconciliation, journal
comparison and deterministic replay clean at the end; and a scheduled
catch-up job that fails halfway backs off and retries only the unfinished
account without duplicates. Paper order state cannot be rewritten by stray
writes (ADR 0078): `PaperOrder.save()` only accepts a transition issued by
`transition_order`, which persists just the OMS state columns, `PaperFill`
rows are append-only, `client_order_id` conflicts return a validation error
instead of replaying a different order, and the database rejects filled
orders without a `filled_at` and ledger entries with a negative balance
(`backend/tests/test_paper_oms_ownership.py`,
`backend/tests/test_paper_db_integrity.py`). The paper risk gate lives in
`apps/paper_trading/risk_engine.py` (ADR 0079), which imports no service, OMS
or strategy code and receives held quantity, daily loss and drawdown through
an injected metrics adapter, so limit evaluation is proven with plain stubs
(`backend/tests/test_risk_engine_independence.py`) and a service-layer
refactor cannot silently change it. Scheduled-job supervision (ADR 0080)
raises a `service_health` alert in every active workspace when a
Beat-scheduled job with recorded runs shows no activity for three of its
intervals, and resolves it when the job runs again
(`backend/tests/test_scheduled_job_liveness.py`), so a periodic paper task
that silently stops being scheduled is visible even while Beat and workers
otherwise look healthy. Operators get a read-only snapshot of autonomous
paper operation per workspace from `paper_operations_status` (ADR 0081,
`GET .../paper/operations/status/`), which reports pause kinds and reasons,
link lag, overdue or dead-lettered paper jobs and open alerts without
writing or clearing anything
(`backend/tests/test_paper_operations_status.py`). The autonomous paper
acceptance suite (`backend/tests/test_paper_autonomous_acceptance.py`,
ADR 0082) drives the loop only through the scheduled tasks and the job
ledger, with bars arriving one by one, and checks the operator status after
every stage: a healthy loop, a worker dying mid-catch-up and recovering
without duplicates, a tampered account halted by reconciliation and resumed
after repair without trading the halted bars, a stalled catch-up worker
degrading to link auto-pause until an operator resume, and the kill switch
skipping the paused window. Research results are pinned in a workspace-scoped
experiment registry (ADR 0083): a completed backtest run is registered under a
deterministic fingerprint of its definition, data hash and engine version, so
duplicates collapse to the existing record, and verification reruns the
pinned backtest and reports data changes, engine-version changes, definition
drift and result drift separately
(`backend/tests/test_experiment_registry.py`). Hypotheses and plans can be
pinned before results exist (ADR 0087): a pre-registered run accepts only a
completed run that hashes to the registered definition, and every sweep or
walk-forward study is pinned as one batch-level experiment whose verification
reruns every completed run and compares the rebuilt batch summary with the
registered snapshot (`backend/tests/test_experiment_preregistration.py`).
Experiments can be archived as checksummed JSON bundles or runs CSV through
the download API or the `export_experiment` command, and every export is
audited; piling up old research rows is bounded by opt-in retention that never
deletes runs pinned by an experiment or pinned batch
(`backend/tests/test_experiment_export_retention.py`). Every verification is
also stored as an `ExperimentVerification` row with the caller, so the
backtests page shows a reproducibility badge and the full verification
history without trusting audit metadata parsing
(`backend/tests/test_experiment_verification_history.py`). Market data from every
provider passes one adapter contract (ADR 0084): rows are validated,
timezone-aware UTC, oldest first and inside the requested window, adapters
never write to the database and provider failures raise a single error type,
proven for Binance, Kraken, Yahoo Finance, Stooq and the CSV reader by the
shared conformance suite (`backend/tests/test_market_data_adapter_contract.py`).
Adapter
selection comes from one registry keyed by `provider_name` with declared
capabilities (markets, timeframes, exchanges), so a provider is never asked
for a request it does not support and a misconfigured provider name fails
loudly instead of silently choosing another feed (ADR 0085;
`backend/tests/test_market_provider_registry.py`). A scheduled drift check
probes every registered provider with a tiny recent window without writing
candles, validates the answer against the adapter contract and raises a
`service_health` alert in every active workspace until the provider is clean
again (ADR 0086; `backend/tests/test_provider_drift_check.py`). An opt-in live
smoke test probes the real provider endpoints through the same contract and
is skipped unless `AEGIS_TEST_LIVE_PROVIDERS` is set, so provider HTML
browser challenges fail loudly instead of hiding behind fake transports
(ADR 0090; `backend/tests/test_live_provider_smoke.py`). Further fault
injection is covered by: worker
crash recovery and expired job leases
(`backend/tests/test_platform_acceptance.py`); atomic backup writes and
restore-drill checks (`backend/tests/test_backup_storage_failures.py`,
`backend/tests/test_feature_coverage.py`); resource exhaustion, including
backtest range caps for the main and signal timeframe
(`backend/tests/test_resource_limits.py`) and sandbox/paper concurrency
(`backend/tests/test_sandbox_concurrency.py`); and network interruption:
market-data sync falling back from Binance to Kraken when the primary provider
errors, with both providers failing and the disabled switch
(`backend/tests/test_markets_tasks.py`), plus real-time stream reconnect,
stream-list changes, region blocks and heartbeat reporting
(`backend/tests/test_realtime.py`). Dependency and image scanning
(T-19): the backend `pip-audit` job and the frontend `bun audit` job are
blocking (both clean locally against the current requirements and
`bun.lock`), and the `container-scan` job scans the backend, runner and
frontend images with Trivy; the frontend image applies Debian security
updates and the runner pins `docker:29.10-cli`, with all three images clean
under a local scan. The same three checks run nightly in the scheduled
`Security scan` workflow, which opens or updates a `security-scan` issue on
failure.

Review this document when adding a trust boundary (a new external service, a
new execution path, a new unauthenticated endpoint) or when a control listed
here changes.
