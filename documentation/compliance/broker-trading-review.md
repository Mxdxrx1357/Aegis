# Broker Trading Legal and Compliance Review

This is an engineering checklist, not legal advice. A qualified lawyer in each
target jurisdiction must review the live trading feature before public release.

## Scope

The live trading feature lets workspace members connect a broker account,
route automatic strategy links to it, and send market or limit orders. It also
stores account snapshots, positions, orders, reconciliation reports and audit
events.

## Before live trading is enabled

- [ ] Broker agreement: confirm each broker's API terms allow third-party
      order routing and automated trading. Alpaca, Binance, Interactive
      Brokers and MT5 bridge operators each have their own API agreement.
- [ ] Trade-only keys: ask users to create API keys with trading permission
      only. Keys must not allow withdrawals or transfers. The API rejects
      credentials that declare withdrawal or transfer permission, but the
      broker controls key permissions. Add a screenshot or guide per provider.
- [ ] Two-person approval: live mode needs a request by one member and
      approval by a second owner or admin. The approver confirms the risk
      terms. Keep this control on for production.
- [ ] Server flag: keep `AEGIS_ALLOW_LIVE_TRADING=false` until the review is
      complete. Record who turned it on and when.
- [ ] Readiness preflight: run `python manage.py live_trading_preflight
      --strict` on the target deployment and archive the JSON output
      (`--json`). It is read-only, contacts no broker and prints no
      credentials. It must be ready before the server flag is turned on and
      again after any broker connection, key or risk-limit change.
- [ ] Disclosures: show a clear risk notice before live approval: automated
      trading can lose money quickly, orders are final, and the user is
      responsible for strategy code and order sizes.
- [ ] Suitability and jurisdiction: check that live trading is allowed for the
      target users and markets. Some jurisdictions restrict automated
      execution, leverage or crypto access.
- [ ] Market data licensing: confirm stored candles and data feeds can be used
      for live signal generation for each provider and exchange.

## Data and record keeping

- Broker credentials are encrypted at rest with `AEGIS_BROKER_ENCRYPTION_KEYS`
  (or `AEGIS_BROKER_ENCRYPTION_KEY`). Rotate keys with
  `python manage.py rotate_broker_credentials`. Do not log secrets.
- Keep audit logs for connections, live approvals, order submissions,
  reconciliation runs and incident actions. `AUDIT_LOG_RETENTION_DAYS`
  controls retention; set it to meet local record-keeping rules.
- Orders, fills, account snapshots and reconciliation reports are stored in
  the workspace database. Export them for the period required by the broker
  agreement or local law.
- Make clear in the privacy policy that account data and order history are
  stored and sent to the connected broker.

## Operations and incident response

- Run the scheduled connection monitor and reconciliation tasks. A failed
  connection opens an incident and a critical workspace alert.
- A reconciliation mismatch opens an incident and an alert. Stop automatic
  links on the connection until a reviewer resolves the mismatch.
- Keep a runbook for broker outages, wrong symbol mapping, rejected orders
  and key rotation. Record decisions in the incident log.
- Have a named owner for live trading operations and a backup reviewer for
  two-person approval.

## Open items for launch

1. Legal sign-off for each jurisdiction where the app is offered.
2. Provider-specific API key guides and permission screenshots.
3. Terms of service, risk disclosure and privacy policy updates.
4. Review of audit and order record retention against local rules.
5. A dry run of the incident runbook and key rotation on staging.
