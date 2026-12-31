"""Create a demo user, workspace and sample data for local exploration.

The command is idempotent: run it more than once and it never duplicates rows.
Existing provider candles are kept, missing or short series are filled, and a
series holding only generated demo bars is replaced with provider history when
a provider answers (see ADR 0095). Use it after ``migrate`` to fill every
dashboard page with sample data.
"""

import logging
import math
import random
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.backtesting.engine import Bar, simulate
from apps.backtesting.models import BacktestRun
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.live import fetch_candle_history
from apps.markets.models import Candle, Instrument
from apps.markets.provenance import SEED_SOURCE
from apps.paper_trading.models import PaperAccount
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    place_order,
    record_equity_snapshot,
)
from apps.strategies.models import Strategy
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership, Workspace
from apps.workspaces.services import create_workspace

DEMO_EMAIL = "demo@aegis.test"
DEMO_PASSWORD = "Vault-9-River-2026!"
DEMO_WORKSPACE_NAME = "Demo Desk"

# Demo instruments: crypto pairs get hourly and daily history from Binance,
# while US stocks and ETFs only have daily bars from the equities providers.
CRYPTO_SPECS = [
    ("BTCUSDT", "Bitcoin / USDT", "BTC", Decimal("60000")),
    ("ETHUSDT", "Ether / USDT", "ETH", Decimal("3000")),
    ("BNBUSDT", "BNB / USDT", "BNB", Decimal("600")),
    ("SOLUSDT", "Solana / USDT", "SOL", Decimal("150")),
    ("XRPUSDT", "XRP / USDT", "XRP", Decimal("0.60")),
    ("ADAUSDT", "Cardano / USDT", "ADA", Decimal("0.50")),
    ("DOGEUSDT", "Dogecoin / USDT", "DOGE", Decimal("0.15")),
    ("LTCUSDT", "Litecoin / USDT", "LTC", Decimal("80")),
]
EQUITY_SPECS = [
    ("AAPL", "Apple Inc.", Decimal("190")),
    ("MSFT", "Microsoft Corporation", Decimal("430")),
    ("NVDA", "NVIDIA Corporation", Decimal("130")),
    ("TSLA", "Tesla, Inc.", Decimal("250")),
    ("AMZN", "Amazon.com, Inc.", Decimal("210")),
    ("GOOGL", "Alphabet Inc.", Decimal("180")),
    ("META", "Meta Platforms, Inc.", Decimal("500")),
    ("SPY", "SPDR S&P 500 ETF Trust", Decimal("550")),
    ("QQQ", "Invesco QQQ Trust", Decimal("480")),
]

MOMENTUM_CODE = '''def generate_signals(prices, parameters):
    fast = int(parameters.get("fast", 5))
    slow = int(parameters.get("slow", 20))
    signals = [0] * len(prices)
    for index in range(slow, len(prices)):
        fast_average = sum(prices[index - fast + 1:index + 1]) / fast
        slow_average = sum(prices[index - slow + 1:index + 1]) / slow
        signals[index] = 1 if fast_average > slow_average else 0
    return signals
'''


def _price(value: float) -> Decimal:
    return Decimal(f"{value:.2f}")


def _make_candles(
    *, start: datetime, count: int, base: Decimal, step_seconds: int, seed: str = ""
):
    """Return deterministic, market-like candles for offline demos.

    Used only when no market data provider is reachable (and by
    ``--synthetic``). Prices follow a seeded random walk whose volatility
    clusters and whose wicks and volume change bar by bar, so the chart looks
    like a price series instead of a smooth wave. The rows are generated demo
    data and are labelled with the seed source, never passed off as real.
    """
    rng = random.Random(f"{seed}:{base}:{step_seconds}")
    price = float(base)
    # Hourly bars move roughly 0.35%; longer bars scale with the square root
    # of their length.
    unit_vol = 0.0035 * math.sqrt(max(step_seconds, 60) / 3600.0)
    drift = rng.uniform(-0.15, 0.3) * unit_vol
    records = []
    for index in range(count):
        timestamp = start + timedelta(seconds=step_seconds * index)
        vol = unit_vol * (0.5 + 0.9 * rng.random())
        if rng.random() < 0.05:
            vol *= 2.0
        change = rng.gauss(drift, vol)
        open_price = price
        close_price = max(1.0, open_price * (1 + change))
        top = max(open_price, close_price)
        bottom = min(open_price, close_price)
        upper = top + max(top * vol * abs(rng.gauss(0, 1)) * 0.55, 0.02)
        lower = max(0.01, bottom - max(bottom * vol * abs(rng.gauss(0, 1)) * 0.55, 0.02))
        open_q = _price(open_price)
        close_q = _price(close_price)
        high_q = max(_price(upper), open_q, close_q)
        low_q = min(_price(lower), open_q, close_q)
        volume = (2 + rng.expovariate(1 / 6.0)) * (1 + 6 * abs(change))
        records.append(
            CandleRecord(
                timestamp=timestamp,
                open=open_q,
                high=high_q,
                low=low_q,
                close=close_q,
                volume=Decimal(f"{volume:.6f}"),
            )
        )
        price = close_price
    return records


def _floor_hour(now: datetime) -> datetime:
    return now.astimezone(dt_timezone.utc).replace(minute=0, second=0, microsecond=0)


def _floor_day(now: datetime) -> datetime:
    return now.astimezone(dt_timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


class Command(BaseCommand):
    help = "Create a demo user, workspace, candles, strategy and paper account."

    def add_arguments(self, parser):
        parser.add_argument("--email", default=DEMO_EMAIL)
        parser.add_argument("--password", default=DEMO_PASSWORD)
        parser.add_argument("--workspace", default=DEMO_WORKSPACE_NAME)
        parser.add_argument(
            "--synthetic",
            action="store_true",
            help=(
                "Skip market data providers and generate deterministic demo "
                "candles instead of real provider history."
            ),
        )

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        password = options["password"]
        workspace_name = options["workspace"].strip()
        now = timezone.now()

        with transaction.atomic():
            user, created_user = User.objects.get_or_create(email=email)
            if created_user or not user.has_usable_password():
                user.set_password(password)
                user.save(update_fields=["password"])

            workspace = Workspace.objects.filter(
                created_by=user, name=workspace_name
            ).first()
            if workspace is None:
                workspace = create_workspace(name=workspace_name, owner=user)
            Membership.objects.get_or_create(
                workspace=workspace,
                user=user,
                defaults={"role": Membership.Role.OWNER},
            )

            instruments = self._ensure_instruments(
                now, synthetic=options["synthetic"]
            )
            strategy = self._ensure_strategy(workspace=workspace, user=user)
            version = strategy.versions.order_by("-version").first()
            account = self._ensure_account(workspace=workspace, user=user)
            self._ensure_orders(
                account=account,
                instrument=instruments[0],
                user=user,
            )
            if account is not None:
                for days_ago in (2, 1, 0):
                    record_equity_snapshot(
                        account, at=now - timedelta(days=days_ago)
                    )
            if version is not None and instruments:
                self._ensure_link(
                    account=account,
                    version=version,
                    instrument=instruments[0],
                    user=user,
                )
                self._ensure_backtest(
                    workspace=workspace,
                    version=version,
                    instrument=instruments[0],
                    user=user,
                )

        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
        self.stdout.write(f"Email: {email}")
        if created_user:
            self.stdout.write(f"Password: {password}")
        else:
            self.stdout.write("User already existed; password was not changed.")
        self.stdout.write(f"Workspace: {workspace.name} ({workspace.id})")
        if account is not None:
            self.stdout.write(f"Paper account: {account.name}")

    def _seed_series(
        self,
        *,
        instrument,
        timeframe,
        count,
        now,
        base,
        step,
        start,
        synthetic,
        generated=False,
    ):
        """Fill one series with real provider history, else generated demo bars.

        Real history replaces whatever the series held before, so a series is
        never a mix of provider and generated candles (their price levels
        differ and the seam would look like a huge price jump).
        """
        if not synthetic:
            try:
                result = fetch_candle_history(
                    instrument, timeframe, bars=count, now=now, replace=True
                )
            except Exception as exc:  # provider unreachable or refused
                self.stderr.write(
                    f"Real market data unavailable for {instrument.symbol} "
                    f"{timeframe} ({exc}); using generated demo candles."
                )
            else:
                if result.accepted > 0:
                    return
                self.stderr.write(
                    f"No real market data returned for {instrument.symbol} "
                    f"{timeframe}; using generated demo candles."
                )
            if generated:
                # The series already holds a complete generated window; keep
                # it rather than layering a second generated window on top.
                return
        records = _make_candles(
            start=start,
            count=count,
            base=base,
            step_seconds=step,
            seed=instrument.symbol,
        )
        with transaction.atomic():
            Candle.objects.filter(
                instrument=instrument, timeframe=timeframe
            ).delete()
            ingest_candles(
                instrument=instrument,
                timeframe=timeframe,
                records=records,
                source=SEED_SOURCE,
            )

    def _ensure_series(
        self,
        *,
        instrument,
        timeframe,
        minimum,
        count,
        now,
        base,
        step,
        start,
        synthetic,
    ):
        """Fill a missing or thin series; upgrade generated bars to real ones.

        A series that holds fewer than `minimum` bars is filled (or topped
        up into a clean provider-only series). A generated fallback series is
        retried on every run, because the command prefers real provider
        history whenever it is reachable.
        """
        stored_rows = Candle.objects.filter(
            instrument=instrument, timeframe=timeframe
        )
        stored = stored_rows.count()
        generated = stored_rows.filter(source=SEED_SOURCE).exists()
        if stored >= minimum and (synthetic or not generated):
            return
        self._seed_series(
            instrument=instrument,
            timeframe=timeframe,
            count=count,
            now=now,
            base=base,
            step=step,
            start=start,
            synthetic=synthetic,
            generated=generated,
        )

    def _ensure_instruments(self, now, *, synthetic=False):
        instruments = []
        for symbol, name, base, price in CRYPTO_SPECS:
            instrument, _ = Instrument.objects.get_or_create(
                market=Instrument.Market.CRYPTO,
                exchange="BINANCE",
                symbol=symbol,
                defaults={
                    "name": name,
                    "base_currency": base,
                    "quote_currency": "USDT",
                },
            )
            self._ensure_series(
                instrument=instrument,
                timeframe=Candle.Timeframe.H1,
                minimum=100,
                count=240,
                now=now,
                base=price,
                step=3600,
                start=_floor_hour(now) - timedelta(seconds=3600 * 240),
                synthetic=synthetic,
            )
            self._ensure_series(
                instrument=instrument,
                timeframe=Candle.Timeframe.D1,
                minimum=30,
                count=60,
                now=now,
                base=price,
                step=86400,
                start=_floor_day(now) - timedelta(days=60),
                synthetic=synthetic,
            )
            instruments.append(instrument)
        # Equities providers (Yahoo, Stooq) only serve daily bars, so stocks
        # and funds are seeded daily only; their chart timeframes follow the
        # instrument's available_timeframes from the API.
        for symbol, name, price in EQUITY_SPECS:
            instrument, _ = Instrument.objects.get_or_create(
                market=Instrument.Market.EQUITY,
                exchange="NASDAQ",
                symbol=symbol,
                defaults={
                    "name": name,
                    "base_currency": symbol,
                    "quote_currency": "USD",
                },
            )
            self._ensure_series(
                instrument=instrument,
                timeframe=Candle.Timeframe.D1,
                minimum=30,
                count=180,
                now=now,
                base=price,
                step=86400,
                start=_floor_day(now) - timedelta(days=180),
                synthetic=synthetic,
            )
            instruments.append(instrument)
        return instruments

    def _ensure_strategy(self, *, workspace, user):
        strategy = Strategy.objects.filter(workspace=workspace, name="Momentum").first()
        if strategy is None:
            strategy = create_strategy(
                workspace=workspace,
                name="Momentum",
                description="Simple moving-average crossover demo strategy.",
                created_by=user,
            )
        if not strategy.versions.exists():
            add_strategy_version(
                strategy=strategy,
                code=MOMENTUM_CODE,
                parameters={"fast": 5, "slow": 20},
                created_by=user,
            )
        return strategy

    def _ensure_account(self, *, workspace, user):
        account = PaperAccount.objects.filter(
            workspace=workspace, name="Paper Desk"
        ).first()
        if account is None:
            account = create_account(
                workspace=workspace,
                name="Paper Desk",
                initial_cash=Decimal("10000"),
                created_by=user,
                max_order_value=Decimal("5000"),
                max_position_value=Decimal("7500"),
                daily_loss_limit=Decimal("1000"),
            )
        return account

    def _ensure_orders(self, *, account, instrument, user):
        if account.orders.exists():
            return
        place_order(
            account=account,
            instrument=instrument,
            side="buy",
            quantity=Decimal("0.05"),
            created_by=user,
        )
        place_order(
            account=account,
            instrument=instrument,
            side="buy",
            quantity=Decimal("0.02"),
            order_type="limit",
            limit_price=Decimal("30000"),
            created_by=user,
        )

    def _ensure_backtest(self, *, workspace, version, instrument, user):
        if BacktestRun.objects.filter(workspace=workspace, status="completed").exists():
            return
        candles = list(
            Candle.objects.filter(instrument=instrument, timeframe="1h").order_by(
                "timestamp"
            )
        )
        if len(candles) < 2:
            return
        bars = [
            Bar(
                timestamp=candle.timestamp,
                open=candle.open,
                high=candle.high,
                low=candle.low,
                close=candle.close,
            )
            for candle in candles
        ]
        closes = [float(candle.close) for candle in candles]
        signals = [
            1 if index >= 10 and closes[index] > closes[index - 10] else 0
            for index in range(len(closes))
        ]
        result = simulate(
            candles=bars,
            signals=signals,
            initial_capital=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("5"),
            timeframe="1h",
        )
        money = lambda value: format(  # noqa: E731
            Decimal(value).quantize(Decimal("0.0000000001")), "f"
        )
        quantity = lambda value: format(  # noqa: E731
            Decimal(value).quantize(Decimal("0.000000000001")), "f"
        )
        stamp = lambda value: value.isoformat().replace("+00:00", "Z")  # noqa: E731
        BacktestRun.objects.create(
            workspace=workspace,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            start=bars[0].timestamp,
            end=bars[-1].timestamp,
            initial_capital=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("5"),
            parameters={"fast": 10},
            status=BacktestRun.Status.COMPLETED,
            metrics=result.metrics,
            equity_curve=[
                {"timestamp": stamp(timestamp), "equity": money(equity)}
                for timestamp, equity in result.equity_curve
            ],
            trades=[
                {
                    "timestamp": stamp(trade.timestamp),
                    "side": trade.side,
                    "quantity": quantity(trade.quantity),
                    "price": money(trade.price),
                    "fee": money(trade.fee),
                }
                for trade in result.trades
            ],
            created_by=user,
        )

    def _ensure_link(self, *, account, version, instrument, user):
        if account.strategy_links.exists():
            return
        create_strategy_link(
            account=account,
            strategy_version=version,
            instrument=instrument,
            timeframe=Candle.Timeframe.H1,
            quantity=Decimal("0.01"),
            created_by=user,
        )
