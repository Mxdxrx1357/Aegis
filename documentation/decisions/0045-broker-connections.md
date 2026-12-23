# ADR 0045: Broker Connections and Live Orders

## Status

Accepted (first live-trading slice).

## Context

Aegis started as a paper-only platform. Users now want a real trading
experience with connected broker accounts beside backtesting. That needs a
careful path from simulation to live orders.

## Decision

1. Add a `brokers` app with workspace-scoped `BrokerConnection` and
   `BrokerOrder` models.
2. Support two providers first: a local simulated broker and Alpaca. Each
   connection has a `paper` or `live` mode.
3. Encrypt credentials at rest with `cryptography.fernet` using
   `AEGIS_BROKER_ENCRYPTION_KEY` (falling back to the Django secret key).
   Never return credentials from the API.
4. Block live connections and live orders unless
   `AEGIS_ALLOW_LIVE_TRADING=true`. Check the flag when a connection is made
   and again on every order.
5. Keep broker orders separate from paper trading orders. Automatic strategy
   links still use paper trading until routing is designed and tested.
6. Audit connection, verification, disable and order events without secrets.

## Consequences

- Users can connect a paper broker and send manual orders from `/brokers`.
- Live orders are possible only after an explicit server setting.
- Routing automatic strategy signals to broker connections, streaming broker
  positions and adding more providers remain follow-up work.
