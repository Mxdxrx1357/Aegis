"""Tests for stored experiment verification history (ADR 0089)."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.experiments import register_experiment, verify_experiment
from apps.backtesting.models import (
    BacktestRun,
    Experiment,
    ExperimentVerification,
)
from apps.backtesting.services import create_backtest_run, execute_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace

SIGNALS = [1, 1, 1, 1]


class VerificationHistoryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.owner,
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        self.end = datetime(2025, 1, 1, 23, tzinfo=dt_timezone.utc)
        rows = []
        for index, price in enumerate([100, 101, 102, 103]):
            value = Decimal(str(price))
            rows.append(
                Candle(
                    instrument=self.instrument,
                    timeframe="1h",
                    timestamp=self.start + timedelta(hours=index),
                    open=value,
                    high=value,
                    low=value,
                    close=value,
                    volume=Decimal("1"),
                )
            )
        Candle.objects.bulk_create(rows)
        self.client = APIClient()

    def make_experiment(self, **kwargs):
        run = create_backtest_run(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            parameters={},
            created_by=self.owner,
        )
        run = execute_backtest_run(
            run.id, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        experiment, _ = register_experiment(
            workspace=self.workspace, run=run, created_by=self.owner, **kwargs
        )
        return run, experiment

    def verify_url(self, experiment):
        return (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
            f"{experiment.id}/verify/"
        )

    def history_url(self, experiment):
        return (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
            f"{experiment.id}/verifications/"
        )

    def detail_url(self, experiment):
        return (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
            f"{experiment.id}/"
        )

    def list_url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"

    def test_each_verification_appends_a_stored_report(self):
        _run, experiment = self.make_experiment(name="Stored")

        first = verify_experiment(
            experiment,
            runner=FakeStrategyRunner(signals=SIGNALS),
            actor=self.owner,
        )
        second = verify_experiment(
            experiment,
            runner=FakeStrategyRunner(signals=SIGNALS),
            actor=self.viewer,
        )

        self.assertNotEqual(first["verification_id"], second["verification_id"])
        rows = list(ExperimentVerification.objects.filter(experiment=experiment))
        self.assertEqual(len(rows), 2)
        latest = rows[0]
        self.assertEqual(latest.id, second["verification_id"])
        self.assertEqual(latest.verified_by_id, self.viewer.id)
        self.assertTrue(latest.reproducible)
        self.assertTrue(latest.matched)
        self.assertTrue(latest.run_available)
        self.assertFalse(latest.definition_changed)
        self.assertFalse(latest.data_changed)
        self.assertFalse(latest.engine_changed)
        self.assertEqual(latest.kind, Experiment.Kind.RUN)
        self.assertEqual(latest.changed_fields, [])
        self.assertEqual(latest.report["experiment_id"], str(experiment.id))
        self.assertEqual(latest.report["fingerprint"], experiment.fingerprint)
        self.assertIn("stored_metrics", latest.report)

        older = rows[1]
        self.assertEqual(older.id, first["verification_id"])
        self.assertEqual(older.verified_by_id, self.owner.id)

        audit = AuditLog.objects.filter(
            workspace=self.workspace, action="experiment.verified"
        ).order_by("id")
        self.assertEqual(audit.count(), 2)
        self.assertEqual(audit[0].actor_id, self.owner.id)
        self.assertEqual(audit[0].metadata["verification_id"], first["verification_id"])
        self.assertEqual(audit[1].metadata["verification_id"], second["verification_id"])

    def test_verification_without_actor_is_stored_as_system_event(self):
        _run, experiment = self.make_experiment(name="System")
        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        row = ExperimentVerification.objects.get(pk=result["verification_id"])
        self.assertIsNone(row.verified_by_id)
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.verified"
        )
        self.assertIsNone(audit.actor_id)

    def test_drift_is_stored_as_not_reproducible(self):
        run, experiment = self.make_experiment(name="Drift")
        BacktestRun.objects.filter(pk=run.pk).update(engine_version="old-engine")

        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        self.assertFalse(result["reproducible"])
        row = ExperimentVerification.objects.get(pk=result["verification_id"])
        self.assertFalse(row.reproducible)
        self.assertTrue(row.engine_changed)
        self.assertTrue(row.definition_changed)
        self.assertEqual(row.changed_fields, [])
        self.assertFalse(row.report["reproducible"])

    def test_missing_pinned_result_is_stored(self):
        run, experiment = self.make_experiment(name="Missing")
        BacktestRun.objects.filter(pk=run.pk).delete()
        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        self.assertFalse(result["reproducible"])
        self.assertFalse(result["run_available"])
        row = ExperimentVerification.objects.get(pk=result["verification_id"])
        self.assertFalse(row.run_available)
        self.assertFalse(row.reproducible)

    def test_api_records_actor_and_history_is_newest_first(self):
        _run, experiment = self.make_experiment(name="API")
        self.client.force_authenticate(user=self.owner)

        with patch(
            "apps.backtesting.tasks.get_runner",
            return_value=FakeStrategyRunner(signals=SIGNALS),
        ):
            first = self.client.post(self.verify_url(experiment))
            self.assertEqual(first.status_code, status.HTTP_200_OK)
            self.assertIn("verification_id", first.data)
            self.client.force_authenticate(user=self.viewer)
            # Viewers can read history but cannot trigger verification.
            self.assertEqual(
                self.client.post(self.verify_url(experiment)).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.client.force_authenticate(user=self.owner)
            second = self.client.post(self.verify_url(experiment))
            self.assertEqual(second.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.viewer)
        history = self.client.get(self.history_url(experiment))
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        rows = history.data
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["id"], second.data["verification_id"])
        self.assertEqual(rows[0]["verified_by_id"], self.owner.id)
        self.assertTrue(rows[0]["reproducible"])
        self.assertEqual(rows[0]["changed_fields"], [])
        self.assertEqual(rows[0]["report"]["fingerprint"], experiment.fingerprint)
        self.assertIsNotNone(rows[0]["created_at"])
        self.assertEqual(rows[1]["id"], first.data["verification_id"])

        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(self.history_url(experiment)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.get(
                f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
                "00000000-0000-0000-0000-000000000000/verifications/"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_experiment_payloads_expose_latest_verification_badge(self):
        _run, experiment = self.make_experiment(name="Badge")
        self.client.force_authenticate(user=self.owner)

        detail = self.client.get(self.detail_url(experiment))
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertIsNone(detail.data["last_verification"])

        listed = self.client.get(self.list_url())
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        item = next(row for row in listed.data if row["id"] == str(experiment.id))
        self.assertIsNone(item["last_verification"])

        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )

        detail = self.client.get(self.detail_url(experiment))
        latest = detail.data["last_verification"]
        self.assertIsNotNone(latest)
        self.assertEqual(latest["id"], result["verification_id"])
        self.assertTrue(latest["reproducible"])
        self.assertTrue(latest["matched"])

        listed = self.client.get(self.list_url())
        item = next(row for row in listed.data if row["id"] == str(experiment.id))
        self.assertEqual(item["last_verification"]["id"], result["verification_id"])
        self.assertNotIn("verifications", item)

    def test_batch_verification_is_stored_with_its_report(self):
        from apps.backtesting.batches import create_parameter_sweep

        batch = create_parameter_sweep(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            parameter_grid={"lookback": [2, 3]},
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            created_by=self.owner,
            experiment_name="Batch badge",
        )
        from apps.backtesting.batches import execute_backtest_batch

        execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        experiment = Experiment.objects.get(workspace=self.workspace)
        result = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertTrue(result["reproducible"], result)
        row = ExperimentVerification.objects.get(pk=result["verification_id"])
        self.assertEqual(row.kind, Experiment.Kind.BATCH)
        self.assertTrue(row.reproducible)
        self.assertEqual(len(row.report["runs"]), 2)
        self.assertEqual(row.report["batch_id"], str(batch.id))

    def test_pruning_the_experiment_removes_its_history(self):
        _run, experiment = self.make_experiment(name="Cascade")
        verify_experiment(experiment, runner=FakeStrategyRunner(signals=SIGNALS))
        self.assertEqual(
            ExperimentVerification.objects.filter(experiment=experiment).count(), 1
        )
        experiment.delete()
        self.assertEqual(ExperimentVerification.objects.count(), 0)