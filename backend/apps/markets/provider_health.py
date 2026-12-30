"""Scheduled drift check for market data providers.

The adapter conformance suite proves every provider against fake transports,
but a live provider can change its payload at any time. ``probe_provider``
fetches a tiny recent window from one registered provider and checks the
answer against the adapter contract without writing to the database:
timezone-aware UTC rows, aligned to the timeframe (``is_aligned``), inside
the inclusive window, strictly ascending, one per timestamp, passing
``validate_record``, labelled with the provider's own ``provider_name``.

``check_provider_contracts`` runs the probe for every registered provider,
raises a ``service_health`` alert in each active workspace when a provider
fails (source type ``market_data_provider``, source id = provider name) and
resolves it on the next clean check. A provider error, an unexpected
exception or a contract violation all count as a failed check; one provider
failing never stops the others from being checked.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from apps.markets.adapters import registry
from apps.markets.adapters.registry import ProviderSpec
from apps.markets.ingestion import (
    CandleRecord,
    adapter_source,
    floor_to_timeframe,
    is_aligned,
    validate_record,
)
from apps.markets.models import Instrument

logger = logging.getLogger(__name__)

SOURCE_TYPE = "market_data_provider"

STEP = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
    "1w": timedelta(weeks=1),
    "1mo": timedelta(days=28),
}

PREFERRED_MARKETS = ("CRYPTO", "FOREX", "EQUITY", "ETF", "INDEX")
PREFERRED_TIMEFRAMES = ("1h", "1d", "4h", "1w", "1mo")

DEFAULT_PROBES = {
    "CRYPTO": {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
        "timeframe": "1h",
    },
    "FOREX": {
        "symbol": "EURUSD",
        "name": "Euro / US Dollar",
        "exchange": "FX",
        "base_currency": "EUR",
        "quote_currency": "USD",
        "timeframe": "1h",
    },
    "EQUITY": {
        "symbol": "AAPL",
        "name": "Apple Inc.",
        "exchange": "NASDAQ",
        "base_currency": "AAPL",
        "quote_currency": "USD",
        "timeframe": "1d",
    },
    "ETF": {
        "symbol": "SPY",
        "name": "SPDR S&P 500 ETF",
        "exchange": "NYSEARCA",
        "base_currency": "",
        "quote_currency": "USD",
        "timeframe": "1d",
    },
    "INDEX": {
        "symbol": "SPY",
        "name": "S&P 500 Index",
        "exchange": "NYSEARCA",
        "base_currency": "",
        "quote_currency": "USD",
        "timeframe": "1d",
    },
}

# Explicit probes for the shipped providers. Other registered providers get a
# probe built from their declared capabilities.
PROVIDER_PROBES = {
    "binance": {"market": "CRYPTO", **DEFAULT_PROBES["CRYPTO"]},
    "kraken": {
        "market": "CRYPTO",
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "exchange": "KRAKEN",
        "base_currency": "BTC",
        "quote_currency": "USD",
        "timeframe": "1h",
    },
    "stooq": {"market": "EQUITY", **DEFAULT_PROBES["EQUITY"]},
    "yahoo": {"market": "EQUITY", **DEFAULT_PROBES["EQUITY"]},
}

# How many bars the probe window spans back from the newest closed bar.
WINDOW_BARS = 3


def probe_request(spec: ProviderSpec) -> tuple[Instrument, str, dict]:
    """Build the tiny probe request for ``spec``.

    Returns ``(instrument, timeframe, config)``. The instrument is not saved;
    the adapters only read its fields. The probe window is computed separately
    by :func:`probe_window`.
    """
    capabilities = spec.capabilities
    config = PROVIDER_PROBES.get(spec.name)
    if config is None:
        market = next(
            (item for item in PREFERRED_MARKETS if item in capabilities.markets),
            None,
        )
        if market is None:
            market = sorted(str(item) for item in capabilities.markets)[0]
        config = {"market": market, **DEFAULT_PROBES.get(market, DEFAULT_PROBES["CRYPTO"])}
    timeframe = config["timeframe"]
    if timeframe not in capabilities.timeframes:
        timeframe = next(
            (item for item in PREFERRED_TIMEFRAMES if item in capabilities.timeframes),
            sorted(str(item) for item in capabilities.timeframes)[0],
        )
    exchange = config["exchange"]
    if capabilities.exchanges is not None and exchange.upper() not in capabilities.exchanges:
        exchange = sorted(capabilities.exchanges)[0]
    instrument = Instrument(
        symbol=config["symbol"],
        name=config["name"],
        market=config["market"],
        exchange=exchange,
        base_currency=config.get("base_currency", ""),
        quote_currency=config["quote_currency"],
    )
    return instrument, timeframe, config


def probe_window(
    timeframe: str, now: datetime, *, bars: int = WINDOW_BARS
) -> tuple[datetime, datetime]:
    end = floor_to_timeframe(now, timeframe)
    step = STEP.get(timeframe, timedelta(hours=1))
    bars = max(1, int(bars))
    start = end - step * (bars - 1)
    return start, end


def validate_provider_records(
    records,
    *,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> list[str]:
    """Return every way ``records`` breaks the adapter contract (empty = ok)."""
    problems: list[str] = []
    if not isinstance(records, list):
        return [f"fetch_candles returned {type(records).__name__}, not a list."]
    if not records:
        problems.append("No candles were returned for a recent probe window.")
    previous: datetime | None = None
    for index, record in enumerate(records):
        if not isinstance(record, CandleRecord):
            problems.append(f"Row {index} is not a CandleRecord.")
            continue
        timestamp = record.timestamp
        if timestamp.tzinfo is None or timestamp.utcoffset() != timedelta(0):
            problems.append(f"Row {index} timestamp is not timezone-aware UTC.")
        else:
            if not is_aligned(timestamp, timeframe):
                problems.append(f"Row {index} timestamp is not aligned to {timeframe}.")
            if timestamp < start or timestamp > end:
                problems.append(f"Row {index} timestamp is outside the requested window.")
            if previous is not None and timestamp <= previous:
                problems.append(f"Row {index} timestamp is not strictly after the previous row.")
            previous = timestamp
        error = validate_record(record, timeframe)
        if error:
            problems.append(f"Row {index}: {error}")
    # One message per kind keeps alert details readable when many rows drift.
    unique: list[str] = []
    for problem in problems:
        if problem not in unique:
            unique.append(problem)
    return unique


def probe_provider(
    spec: ProviderSpec,
    *,
    now: datetime,
    adapter=None,
    window_bars: int | None = None,
) -> dict:
    """Fetch and validate one tiny window from ``spec`` (or ``adapter``).

    ``window_bars`` overrides the default probe window size (``WINDOW_BARS``);
    the opt-in live smoke test uses a slightly wider window so daily providers
    still return rows across weekends and holidays.
    """
    instrument, timeframe, config = probe_request(spec)
    start, end = probe_window(
        timeframe, now, bars=WINDOW_BARS if window_bars is None else window_bars
    )
    result = {
        "provider": spec.name,
        "status": "ok",
        "market": config["market"],
        "instrument": instrument.symbol,
        "exchange": instrument.exchange,
        "timeframe": timeframe,
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "rows": 0,
        "problems": [],
    }
    try:
        if adapter is None:
            adapter = registry.create_adapter(spec.name)
    except Exception as exc:  # noqa: BLE001 - report, do not crash the batch.
        result["status"] = "error"
        result["problems"] = [f"Could not build the adapter: {exc}"]
        return result

    declared = getattr(adapter, "provider_name", "")
    if not isinstance(declared, str) or not declared.strip():
        result["status"] = "drift"
        result["problems"] = ["The adapter does not declare a provider_name."]
        return result
    source = adapter_source(adapter)
    if source != spec.name:
        result["status"] = "drift"
        result["problems"] = [
            f"The adapter labels rows as {source!r} instead of {spec.name!r}."
        ]
        return result

    try:
        records = adapter.fetch_candles(
            instrument=instrument,
            timeframe=timeframe,
            start=start,
            end=end,
        )
    except Exception as exc:  # noqa: BLE001 - any provider failure is a finding.
        result["status"] = "error"
        result["problems"] = [f"{type(exc).__name__}: {exc}"[:300]]
        return result

    problems = validate_provider_records(
        records, timeframe=timeframe, start=start, end=end
    )
    if isinstance(records, list):
        result["rows"] = len(records)
    if problems:
        result["status"] = "drift"
        result["problems"] = problems
    return result


def check_provider_contracts(
    *,
    now: datetime | None = None,
    adapters: Mapping[str, object] | None = None,
) -> dict:
    """Probe every registered provider and raise or resolve workspace alerts."""
    from apps.workspaces.models import Alert, Workspace
    from apps.workspaces.services import raise_alert, resolve_alerts

    now = now or timezone.now()
    workspaces = list(Workspace.objects.filter(is_active=True))
    results: list[dict] = []
    for spec in registry.registered_providers():
        adapter = None
        if adapters is not None:
            adapter = adapters.get(spec.name)
            if adapter is None:
                continue
        result = probe_provider(spec, now=now, adapter=adapter)
        results.append(result)
        for workspace in workspaces:
            if result["status"] == "ok":
                resolve_alerts(
                    workspace=workspace,
                    source_type=SOURCE_TYPE,
                    source_id=spec.name,
                    kind=Alert.Kind.SERVICE_HEALTH,
                )
            else:
                detail = "; ".join(result["problems"][:5])[:500]
                raise_alert(
                    workspace=workspace,
                    kind=Alert.Kind.SERVICE_HEALTH,
                    summary=f"Market data provider check failed: {spec.name}",
                    detail=(
                        f"{result['status']} on {result['instrument']} "
                        f"{result['timeframe']} ({result['window_start']} to "
                        f"{result['window_end']}): {detail}"
                    ),
                    source_type=SOURCE_TYPE,
                    source_id=spec.name,
                )
        if result["status"] != "ok":
            logger.warning(
                "Market data provider %s failed contract check: %s",
                spec.name,
                "; ".join(result["problems"][:5]),
            )
    return {
        "checked": len(results),
        "failed": sum(1 for item in results if item["status"] != "ok"),
        "providers": results,
    }