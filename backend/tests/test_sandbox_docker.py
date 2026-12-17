"""Opt-in test for the real Docker sandbox path.

This test builds the sandbox image and runs one backtest through
``DockerSandboxRunner``. It needs a running Docker daemon, so it is skipped
unless ``AEGIS_TEST_DOCKER=1`` is set. Run it from the backend directory:

    AEGIS_TEST_DOCKER=1 python manage.py test tests.test_sandbox_docker
"""

import os
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import execute_backtest
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder, PaperStrategyLink
from apps.paper_trading.services import create_account, create_strategy_link
from apps.paper_trading.tasks import run_paper_strategy_links
from apps.strategies.sandbox import DockerSandboxRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace

REPO_ROOT = Path(__file__).resolve().parents[2]
SANDBOX_DIR = REPO_ROOT / "infrastructure" / "docker" / "sandbox"
TEST_IMAGE = "aegis-strategy-sandbox:test"

STRATEGY_CODE = """\
def generate_signals(prices, parameters):
    signals = [0]
    for index in range(1, len(prices)):
        signals.append(1 if prices[index] > prices[index - 1] else 0)
    return signals
"""


@unittest.skipUnless(
    os.environ.get("AEGIS_TEST_DOCKER") == "1",
    "Set AEGIS_TEST_DOCKER=1 to run the real Docker sandbox test.",
)
class DockerSandboxBacktestTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if shutil.which("docker") is None:
            raise AssertionError("Docker is required for this test.")
        completed = subprocess.run(
            ["docker", "build", "-t", TEST_IMAGE, str(SANDBOX_DIR)],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()[-1000:]
            raise AssertionError(f"Docker image build failed: {detail}")

    def test_sandbox_image_runs_one_backtest(self):
        user = User.objects.create_user(email="docker-test@aegis.test")
        workspace = create_workspace(name="Docker test desk", owner=user)
        strategy = create_strategy(workspace=workspace, name="Momentum", created_by=user)
        version = add_strategy_version(
            strategy=strategy, code=STRATEGY_CODE, created_by=user
        )
        instrument = Instrument.objects.create(
            symbol="DOCKERTEST",
            name="Docker test pair",
            market=Instrument.Market.CRYPTO,
            exchange="AEGIS",
            base_currency="BASE",
            quote_currency="USD",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        prices = [Decimal("100") + Decimal(index) for index in range(30)]
        prices += [Decimal("129") - Decimal(index) for index in range(1, 31)]
        Candle.objects.bulk_create(
            [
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
                for index, price in enumerate(prices)
            ]
        )

        run = execute_backtest(
            workspace=workspace,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            start=start,
            end=start + timedelta(hours=len(prices) - 1),
            initial_capital=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("5"),
            runner=DockerSandboxRunner(image=TEST_IMAGE),
            created_by=user,
        )

        self.assertEqual(run.status, BacktestRun.Status.COMPLETED)
        self.assertTrue(run.trades)
        self.assertEqual(len(run.equity_curve), len(prices))
        self.assertGreater(run.metrics["number_of_trades"], 0)

    def test_new_candle_triggers_linked_strategy_order_in_sandbox(self):
        user = User.objects.create_user(email="docker-auto@aegis.test")
        workspace = create_workspace(name="Docker auto desk", owner=user)
        strategy = create_strategy(workspace=workspace, name="Momentum", created_by=user)
        version = add_strategy_version(
            strategy=strategy, code=STRATEGY_CODE, created_by=user
        )
        instrument = Instrument.objects.create(
            symbol="DOCKERAUTO",
            name="Docker auto pair",
            market=Instrument.Market.CRYPTO,
            exchange="AEGIS",
            base_currency="BASE",
            quote_currency="USD",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        prices = [Decimal("100") + Decimal(index) for index in range(30)]
        prices += [Decimal("129") - Decimal(index) for index in range(1, 31)]
        Candle.objects.bulk_create(
            [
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
                for index, price in enumerate(prices)
            ]
        )
        account = create_account(
            workspace=workspace, name="Auto", initial_cash=Decimal("10000")
        )
        link = create_strategy_link(
            account=account,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            quantity=Decimal("5"),
            created_by=user,
        )
        new_timestamp = start + timedelta(hours=len(prices))
        record = CandleRecord(
            timestamp=new_timestamp,
            open=Decimal("101"),
            high=Decimal("101"),
            low=Decimal("101"),
            close=Decimal("101"),
            volume=Decimal("10"),
        )

        with patch("apps.paper_trading.tasks.run_paper_strategy_links.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                ingest_candles(
                    instrument=instrument, timeframe="1h", records=[record]
                )
        delay.assert_called_once()

        with patch(
            "apps.paper_trading.services.get_runner",
            return_value=DockerSandboxRunner(image=TEST_IMAGE),
        ):
            processed = run_paper_strategy_links(
                str(instrument.id), "1h", [new_timestamp.isoformat()]
            )

        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, new_timestamp)
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        order = PaperOrder.objects.get(account=account, instrument=instrument)
        self.assertEqual(order.side, PaperOrder.Side.BUY)
        self.assertEqual(order.quantity, Decimal("5"))
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.get().price, Decimal("101"))
        self.assertEqual(
            PaperStrategyLink.objects.get(pk=link.pk).last_candle_at, new_timestamp
        )
