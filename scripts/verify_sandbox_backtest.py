"""Build the strategy sandbox image and run one real backtest end to end.

Usage from the aegis/ repository root, with the backend virtualenv active:

    python scripts/verify_sandbox_backtest.py

The script builds ``aegis-strategy-sandbox:latest``, creates a small
verification workspace with hourly candles and a simple strategy, then submits
one backtest through ``DockerSandboxRunner``. It prints the run metrics and
exits with code 1 on any failure.

The script uses the configured database (SQLite by default). Each run replaces
the previous "Sandbox verification" workspace.
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
SANDBOX_DIR = REPO_ROOT / "infrastructure" / "docker" / "sandbox"
IMAGE = "aegis-strategy-sandbox:latest"

STRATEGY_CODE = """\
def generate_signals(prices, parameters):
    signals = [0]
    for index in range(1, len(prices)):
        signals.append(1 if prices[index] > prices[index - 1] else 0)
    return signals
"""


def build_image() -> bool:
    if shutil.which("docker") is None:
        print("Docker is not installed or not on PATH. Install Docker and try again.")
        return False
    print(f"Building {IMAGE} ...")
    completed = subprocess.run(
        ["docker", "build", "-t", IMAGE, str(SANDBOX_DIR)],
        check=False,
    )
    if completed.returncode != 0:
        print(f"Docker build failed with exit code {completed.returncode}.")
        return False
    return True


def run_backtest() -> int:
    sys.path.insert(0, str(BACKEND_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    import django

    django.setup()

    from django.core.exceptions import ValidationError
    from django.core.management import call_command

    from apps.accounts.models import User
    from apps.backtesting.services import BacktestExecutionError, execute_backtest
    from apps.markets.models import Candle, Instrument
    from apps.strategies.sandbox import DockerSandboxRunner
    from apps.strategies.services import add_strategy_version, create_strategy
    from apps.workspaces.models import Workspace
    from apps.workspaces.services import create_workspace

    call_command("migrate", verbosity=0, interactive=False)

    Workspace.objects.filter(slug="sandbox-verification").delete()
    user = User.objects.filter(email="sandbox-verify@aegis.test").first()
    if user is None:
        user = User.objects.create_user(email="sandbox-verify@aegis.test")

    workspace = create_workspace(name="Sandbox verification", owner=user)
    strategy = create_strategy(
        workspace=workspace,
        name="Simple momentum",
        created_by=user,
    )
    version = add_strategy_version(
        strategy=strategy,
        code=STRATEGY_CODE,
        created_by=user,
    )

    instrument, _ = Instrument.objects.get_or_create(
        market=Instrument.Market.CRYPTO,
        exchange="AEGIS",
        symbol="SANDBOX",
        defaults={
            "name": "Sandbox verification pair",
            "base_currency": "BASE",
            "quote_currency": "USD",
            "tick_size": Decimal("0.01"),
            "lot_size": Decimal("0.001"),
        },
    )

    Candle.objects.filter(instrument=instrument, timeframe="1h").delete()
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    prices = [Decimal("100") + Decimal(index) for index in range(30)]
    prices += [Decimal("129") - Decimal(index) for index in range(1, 31)]
    rows = []
    for index, price in enumerate(prices):
        rows.append(
            Candle(
                instrument=instrument,
                timeframe="1h",
                timestamp=start + timedelta(hours=index),
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal("10"),
            )
        )
    Candle.objects.bulk_create(rows)

    try:
        run = execute_backtest(
            workspace=workspace,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            start=start,
            end=start + timedelta(hours=len(rows) - 1),
            initial_capital=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("5"),
            runner=DockerSandboxRunner(),
            created_by=user,
        )
    except BacktestExecutionError as exc:
        print(f"Backtest failed: {exc}")
        return 1
    except ValidationError as exc:
        print(f"Backtest input is not valid: {exc}")
        return 1

    if run.status != run.Status.COMPLETED or not run.trades:
        print(f"Backtest did not complete with trades (status: {run.status}).")
        return 1

    metrics = run.metrics
    print("Backtest completed through the Docker sandbox.")
    print(f"  Run id:        {run.id}")
    print(f"  Workspace:     {workspace.name} ({workspace.id})")
    print(f"  Final equity:  {metrics.get('final_equity')}")
    print(f"  Total return:  {metrics.get('total_return')}")
    print(f"  Trades:        {metrics.get('number_of_trades')}")
    return 0


def main() -> int:
    if not build_image():
        return 1
    return run_backtest()


if __name__ == "__main__":
    raise SystemExit(main())
