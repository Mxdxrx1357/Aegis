"""Per-link paper performance and comparison with a matching backtest.

The paper metrics use only fills from the link's own orders. The capital base
is ``link.quantity * first reference price`` so a fixed-size link has a stable
return and drawdown denominator. Fees come from stored fills. Slippage cost is
the signed difference between the fill price and the source candle close:
positive means the fill was worse than the reference price.

The matching backtest is a completed run in the same workspace with the same
strategy version, instrument, timeframe, parameters, fee rate and slippage.
A run that covers the paper activity period wins over an older matching run.
"""

from decimal import Decimal

from django.utils.dateparse import parse_datetime

from apps.analytics.risk import max_drawdown
from apps.backtesting.models import BacktestRun
from apps.markets.models import Candle

from .models import PaperFill, PaperOrder, PaperStrategyLink

MONEY_QUANT = Decimal("0.0000000001")
MAX_PERFORMANCE_CANDLES = 5000


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


def _money_text(value: Decimal) -> str:
    return format(_money(value), "f")


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")


def _return_value(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _link_fills(link: PaperStrategyLink) -> list[PaperFill]:
    return list(
        PaperFill.objects.filter(order__source_link=link)
        .select_related("order")
        .order_by("filled_at", "id")
    )


def _drawdown_from_curve(capital_base: Decimal, equities: list[Decimal]) -> float:
    if capital_base <= 0:
        return 0.0
    path = [float(capital_base), *(float(value) for value in equities)]
    if min(path) <= 0:
        return 1.0
    return max_drawdown(path)


def _paper_performance(link: PaperStrategyLink) -> dict:
    fills = _link_fills(link)
    source_times = {
        fill.order.source_candle_at
        for fill in fills
        if fill.order.source_candle_at is not None
    }
    closes = {}
    if source_times:
        closes = dict(
            Candle.objects.filter(
                instrument_id=link.instrument_id,
                timeframe=link.timeframe,
                timestamp__in=source_times,
            ).values_list("timestamp", "close")
        )

    fees = sum((fill.fee for fill in fills), Decimal("0"))
    slippage_cost = Decimal("0")
    turnover_notional = Decimal("0")
    first_reference_price = None
    for fill in fills:
        order = fill.order
        reference = closes.get(order.source_candle_at, fill.price)
        if first_reference_price is None:
            first_reference_price = reference
        signed = fill.quantity if order.side == PaperOrder.Side.BUY else -fill.quantity
        slippage_cost += signed * (fill.price - reference)
        turnover_notional += abs(fill.quantity * fill.price)

    if first_reference_price is None:
        latest = (
            Candle.objects.filter(instrument_id=link.instrument_id, timeframe=link.timeframe)
            .order_by("-timestamp")
            .values_list("close", flat=True)
            .first()
        )
        if latest is not None:
            first_reference_price = latest
    if first_reference_price is None:
        first_reference_price = Decimal("0")
    capital_base = _money(link.quantity * first_reference_price)

    event_times = [
        fill.order.source_candle_at or fill.filled_at
        for fill in fills
    ]
    start = min(event_times) if event_times else link.created_at
    end = link.last_candle_at or max(event_times) if event_times else link.last_candle_at
    candles = []
    if start is not None:
        queryset = Candle.objects.filter(
            instrument_id=link.instrument_id,
            timeframe=link.timeframe,
            timestamp__gte=start,
        )
        if end is not None:
            queryset = queryset.filter(timestamp__lte=end)
        candles = list(queryset.order_by("timestamp")[:MAX_PERFORMANCE_CANDLES])

    sorted_fills = sorted(
        fills,
        key=lambda fill: (fill.order.source_candle_at or fill.filled_at, str(fill.id)),
    )
    cash_flow = Decimal("0")
    position = Decimal("0")
    fill_index = 0
    curve = []
    equities = []
    for candle in candles:
        while (
            fill_index < len(sorted_fills)
            and (sorted_fills[fill_index].order.source_candle_at or sorted_fills[fill_index].filled_at)
            <= candle.timestamp
        ):
            fill = sorted_fills[fill_index]
            order = fill.order
            signed = fill.quantity if order.side == PaperOrder.Side.BUY else -fill.quantity
            if order.side == PaperOrder.Side.BUY:
                cash_flow -= fill.quantity * fill.price + fill.fee
            else:
                cash_flow += fill.quantity * fill.price - fill.fee
            position += signed
            fill_index += 1
        pnl = cash_flow + position * candle.close
        equity = capital_base + pnl
        equities.append(equity)
        curve.append(
            {
                "timestamp": _iso(candle.timestamp),
                "pnl": _money_text(pnl),
                "equity": _money_text(equity),
            }
        )

    if candles:
        final_pnl = cash_flow + position * candles[-1].close
    elif fills:
        final_pnl = cash_flow + position * fills[-1].price
    else:
        final_pnl = Decimal("0")
    final_equity = capital_base + final_pnl
    if equities:
        drawdown = _drawdown_from_curve(capital_base, equities)
    elif capital_base > 0:
        drawdown = _drawdown_from_curve(capital_base, [final_equity])
    else:
        drawdown = 0.0
    total_return = float(final_pnl / capital_base) if capital_base > 0 else 0.0
    turnover = float(turnover_notional / capital_base) if capital_base > 0 else 0.0

    return {
        "link_id": str(link.id),
        "account_id": str(link.account_id),
        "strategy_name": link.strategy_version.strategy.name,
        "version_number": link.strategy_version.version,
        "instrument_symbol": link.instrument.symbol,
        "timeframe": link.timeframe,
        "parameters": link.parameters,
        "start": curve[0]["timestamp"] if curve else None,
        "end": curve[-1]["timestamp"] if curve else None,
        "capital_base": _money_text(capital_base),
        "final_pnl": _money_text(final_pnl),
        "final_equity": _money_text(final_equity),
        "total_return": total_return,
        "max_drawdown": drawdown,
        "fees": _money_text(fees),
        "slippage_cost": _money_text(slippage_cost),
        "trade_count": len(fills),
        "turnover": turnover,
        "equity_curve": curve,
    }


def matching_backtest(link: PaperStrategyLink) -> BacktestRun | None:
    """Find the best completed backtest with the same configuration and costs."""
    queryset = BacktestRun.objects.filter(
        workspace_id=link.account.workspace_id,
        strategy_version_id=link.strategy_version_id,
        instrument_id=link.instrument_id,
        timeframe=link.timeframe,
        parameters=link.parameters,
        fee_rate=link.account.fee_rate,
        slippage_bps=link.account.slippage_bps,
        status=BacktestRun.Status.COMPLETED,
    )
    first_fill = (
        PaperFill.objects.filter(order__source_link=link)
        .select_related("order")
        .order_by("filled_at", "id")
        .first()
    )
    if first_fill is not None:
        first_time = first_fill.order.source_candle_at or first_fill.filled_at
        last_time = link.last_candle_at or first_time
        overlapping = (
            queryset.filter(start__lte=first_time, end__gte=last_time)
            .order_by("-created_at", "-id")
            .first()
        )
        if overlapping is not None:
            return overlapping
    return queryset.order_by("-created_at", "-id").first()


def _backtest_summary(run: BacktestRun) -> dict:
    metrics = run.metrics or {}
    trades = run.trades or []
    fees = sum(
        (Decimal(str(trade.get("fee", "0"))) for trade in trades),
        Decimal("0"),
    )
    opens = {}
    trade_times = []
    for trade in trades:
        raw = trade.get("timestamp")
        if not raw:
            continue
        parsed = parse_datetime(str(raw).replace("Z", "+00:00"))
        if parsed is not None:
            trade_times.append(parsed)
    if trade_times:
        opens = dict(
            Candle.objects.filter(
                instrument_id=run.instrument_id,
                timeframe=run.timeframe,
                timestamp__in=trade_times,
            ).values_list("timestamp", "open")
        )
    slippage_cost = Decimal("0")
    for trade in trades:
        raw = trade.get("timestamp")
        if not raw:
            continue
        parsed = parse_datetime(str(raw).replace("Z", "+00:00"))
        reference = opens.get(parsed)
        if reference is None:
            continue
        quantity = Decimal(str(trade.get("quantity", "0")))
        price = Decimal(str(trade.get("price", "0")))
        signed = quantity if trade.get("side") == "buy" else -quantity
        slippage_cost += signed * (price - reference)

    return {
        "backtest_id": str(run.id),
        "start": _iso(run.start),
        "end": _iso(run.end),
        "parameters": run.parameters,
        "fee_rate": format(run.fee_rate, "f"),
        "slippage_bps": format(run.slippage_bps, "f"),
        "metrics": {
            "total_return": _return_value(metrics.get("total_return")),
            "max_drawdown": _return_value(metrics.get("max_drawdown")),
            "fees": _money_text(fees),
            "slippage_cost": _money_text(slippage_cost),
            "trade_count": int(metrics.get("number_of_trades", len(trades))),
        },
    }


def _comparison(paper: dict, backtest: dict | None) -> dict:
    if backtest is None:
        return {
            "matched": False,
            "backtest_id": None,
            "backtest_start": None,
            "backtest_end": None,
            "metrics": None,
            "differences": None,
        }
    backtest_metrics = backtest["metrics"]
    return {
        "matched": True,
        "backtest_id": backtest["backtest_id"],
        "backtest_start": backtest["start"],
        "backtest_end": backtest["end"],
        "metrics": backtest_metrics,
        "differences": {
            "total_return": (
                paper["total_return"] - backtest_metrics["total_return"]
                if backtest_metrics["total_return"] is not None
                else None
            ),
            "max_drawdown": (
                paper["max_drawdown"] - backtest_metrics["max_drawdown"]
                if backtest_metrics["max_drawdown"] is not None
                else None
            ),
            "fees": _money_text(
                Decimal(paper["fees"]) - Decimal(backtest_metrics["fees"])
            ),
            "slippage_cost": _money_text(
                Decimal(paper["slippage_cost"])
                - Decimal(backtest_metrics["slippage_cost"])
            ),
            "trade_count": paper["trade_count"] - backtest_metrics["trade_count"],
        },
    }


def performance_attribution(workspace) -> dict:
    """Aggregate paper performance by strategy and instrument for a workspace."""
    from apps.workspaces.models import Workspace

    links = (
        PaperStrategyLink.objects.filter(
            account__workspace=workspace, account__archived_at__isnull=True
        )
        .select_related("account", "strategy_version__strategy", "instrument")
        .order_by("account__name", "id")
    )
    groups: dict[tuple[str, str], dict] = {}
    for link in links:
        perf = _paper_performance(link)
        key = (perf["strategy_name"], perf["instrument_symbol"])
        group = groups.setdefault(
            key,
            {
                "strategy": key[0],
                "instrument": key[1],
                "links": 0,
                "trade_count": 0,
                "final_pnl": Decimal("0"),
                "fees": Decimal("0"),
                "slippage_cost": Decimal("0"),
            },
        )
        group["links"] += 1
        group["trade_count"] += perf["trade_count"]
        group["final_pnl"] += Decimal(perf["final_pnl"])
        group["fees"] += Decimal(perf["fees"])
        group["slippage_cost"] += Decimal(perf["slippage_cost"])

    total_pnl = sum((g["final_pnl"] for g in groups.values()), Decimal("0"))
    rows = []
    for group in groups.values():
        contribution = (
            float(group["final_pnl"] / total_pnl) if total_pnl != 0 else 0.0
        )
        rows.append(
            {
                "strategy": group["strategy"],
                "instrument": group["instrument"],
                "links": group["links"],
                "trade_count": group["trade_count"],
                "final_pnl": _money_text(group["final_pnl"]),
                "fees": _money_text(group["fees"]),
                "slippage_cost": _money_text(group["slippage_cost"]),
                "contribution_pct": contribution,
            }
        )
    rows.sort(key=lambda row: row["final_pnl"], reverse=True)
    return {
        "groups": rows,
        "total_final_pnl": _money_text(total_pnl),
        "total_links": links.count() if hasattr(links, "count") else len(links),
    }


def link_performance(link: PaperStrategyLink, *, backtest: BacktestRun | None = None) -> dict:
    """Return paper performance and a side-by-side matching-backtest comparison."""
    paper = _paper_performance(link)
    matched_run = backtest if backtest is not None else matching_backtest(link)
    backtest_data = _backtest_summary(matched_run) if matched_run is not None else None
    return {
        "paper": paper,
        "backtest": backtest_data,
        "comparison": _comparison(paper, backtest_data),
    }
