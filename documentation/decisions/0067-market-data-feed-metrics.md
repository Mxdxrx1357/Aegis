# 0067 - Market-data feed, quality and heartbeat metrics

## Status

Accepted (M7 - Phase 10 analytics and observability).

## Context

Phase 10 asks for market-data latency monitoring and feed availability so an
operator can tell which subsystem failed, when it failed and what was affected.
Before this decision:

- The real-time stream worker already classified late, duplicate and delayed
  events and put the counters in its service heartbeat detail. The stream
  count and connection attempts were there too, but they were only visible by
  reading the System health API or the heartbeat row.
- `/metrics/` reported HTTP traffic, backtests, alerts and sandbox runs. It
  said nothing about market data, so a Prometheus or Grafana dashboard could
  not show a dead feed or a degraded stream.
- Service heartbeat freshness was checked by `service_health` (which raises
  alerts) but was not a metric, so there was no history of when a worker
  stopped reporting.

## Decision

`/metrics/` gains a `_market_gauges()` section read at scrape time from the
database. Like the other database gauges it returns an empty list if the
tables are not ready, and each block is isolated so one failing query does not
drop the rest of the scrape.

1. **`aegis_market_feed_lag_seconds{exchange,timeframe}`** is the number of
   seconds since the latest stored bar for that exchange and timeframe
   *closed*. The close time is the bar start plus its timeframe duration
   (`1m` through `1mo`). Using the close time means a daily bar does not look
   stale just because the next day is still in progress, while a feed that has
   stopped updating keeps growing. Only active instruments are counted.
   Labels are bounded by the exchanges and timeframes that exist in the
   database. A value below zero is reported as zero.
2. **`aegis_market_quality_incidents_open{reason}`** counts open
   `MarketQualityIncident` rows per reason (`missing_data`, `stale`,
   `duplicate`, `outlier`, `clock_drift`, `provider_mismatch`). Every reason
   is emitted even at zero so dashboards see a stable series; muted and
   resolved incidents are not counted.
3. **`aegis_service_heartbeat_age_seconds{service}`** is the age of each
   `ServiceHeartbeat` row, and `NaN` when a service has never reported. One
   series exists per service choice, so a missing worker is visible even
   before `check_service_health` raises an alert on the next run.
4. **Real-time stream counters** come from the latest `realtime_stream`
   heartbeat detail: `aegis_realtime_stream_streams`,
   `aegis_realtime_stream_connection_attempts` and
   `aegis_realtime_stream_events{kind="late|duplicate|delayed"}`. Unknown or
   malformed values in the JSON detail count as zero. These counters are
   per-process on the stream worker and reset when it restarts; the heartbeat
   age shows whether the worker is still alive and the audit logs keep the
   per-event warnings.

Alerting thresholds are intentionally left to Prometheus rules (for example
alert when a liquid timeframe's lag exceeds a few bar lengths, or when a
heartbeat age crosses `SERVICE_HEARTBEAT_STALE_SECONDS`) rather than baked
into the metric. Workspace-facing alerts for quality incidents and stale
heartbeats already exist through `service_health` and
`check_service_health`.

## Consequences

- Dashboards and alert rules can show market-data latency, open quality
  problems, worker liveness and stream event anomalies without querying the
  application API.
- Scraping `/metrics/` runs one grouped aggregate over active instruments'
  candles plus small indexed queries for incidents and heartbeats. If candle
  volume ever makes that aggregate too slow, the lag query can be replaced by
  a periodically refreshed cache without changing the metric names.
- The stream event gauges are counts since the worker started, not rates;
  they are for detecting that anomalies happen, not for precise per-minute
  rates across restarts.
