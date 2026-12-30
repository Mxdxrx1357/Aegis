"""Tests for experiment export bundles and retention policy (ADR 0088)."""

import csv
import io
import json
import tempfile
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.batches import create_parameter_sweep, execute_backtest_batch
from apps.backtesting.experiment_export import (
    CSV_COLUMNS,
    bundle_checksum,
    export_experiment_bundle,
    verify_bundle_checksum,
)
from apps.backtesting.experiments import (
    experiment_fingerprint,
    pre_register_experiment,
    register_experiment,
    verify_experiment,
)
from apps.backtesting.models import BacktestRun, Experiment
from apps.backtesting.retention import (
    prune_old_backtest_runs,
    prune_old_experiments,
)
from apps.backtesting.services import create_backtest_run, execute_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace
from apps.workspaces.tasks import run_data_retention

SIGNALS = [1, 1, 1, 1]


class ExportRetentionTestCase(TestCase):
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

    def make_run(self, *, complete=True, signals=None, parameters=None):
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
            parameters=parameters or {},
            batch_id=uuid.uuid4(),
            created_by=self.owner,
        )
        if complete:
            run = execute_backtest_run(
                run.id, runner=FakeStrategyRunner(signals=signals or SIGNALS)
            )
        return run

    def register_run(self, run=None, **kwargs):
        run = run or self.make_run()
        experiment, _ = register_experiment(
            workspace=self.workspace, run=run, created_by=self.owner, **kwargs
        )
        return experiment

    def make_sweep(self, **kwargs):
        return create_parameter_sweep(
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
            **kwargs,
        )

    def age_run(self, run, days):
        BacktestRun.objects.filter(pk=run.pk).update(
            created_at=timezone.now() - timedelta(days=days)
        )

    def age_experiment(self, experiment, days):
        Experiment.objects.filter(pk=experiment.pk).update(
            created_at=timezone.now() - timedelta(days=days)
        )


class ExperimentBundleTests(ExportRetentionTestCase):
    def test_run_bundle_contains_definition_hashes_metrics_and_verification(self):
        run = self.make_run()
        # Compare against the metrics as the active database stores them:
        # PostgreSQL jsonb can normalise an integral float to an integer.
        run.refresh_from_db()
        experiment = self.register_run(
            run, name="Archived momentum", hypothesis="Trend persists."
        )
        verify_experiment(experiment, runner=FakeStrategyRunner(signals=SIGNALS))

        bundle = export_experiment_bundle(experiment, actor=self.owner)

        self.assertEqual(bundle["bundle_version"], 1)
        self.assertEqual(bundle["kind"], "run")
        self.assertEqual(bundle["workspace_id"], str(self.workspace.id))
        item = bundle["experiment"]
        self.assertEqual(item["id"], str(experiment.id))
        self.assertEqual(item["name"], "Archived momentum")
        self.assertEqual(item["hypothesis"], "Trend persists.")
        self.assertEqual(item["fingerprint"], experiment.fingerprint)
        self.assertEqual(item["definition"]["instrument_symbol"], "BTCUSDT")
        self.assertEqual(item["data_hash"], run.data_hash)
        self.assertEqual(item["engine_version"], run.engine_version)
        self.assertEqual(item["run_id"], str(run.id))
        self.assertEqual(item["metrics"], run.metrics)
        self.assertIsNone(item["batch_id"])

        self.assertEqual(len(bundle["runs"]), 1)
        snapshot = bundle["runs"][0]
        self.assertEqual(snapshot["run_id"], str(run.id))
        self.assertEqual(snapshot["fingerprint"], experiment_fingerprint(run))
        self.assertEqual(snapshot["status"], BacktestRun.Status.COMPLETED)
        self.assertEqual(snapshot["metrics"], run.metrics)
        self.assertEqual(snapshot["definition"]["timeframe"], "1h")

        self.assertIsNotNone(bundle["verification"])
        self.assertTrue(bundle["verification"]["reproducible"])
        self.assertTrue(bundle["verification"]["matched"])
        self.assertIn("recorded_at", bundle["verification"])

        self.assertEqual(bundle["checksum"], bundle_checksum(bundle))
        self.assertTrue(verify_bundle_checksum(bundle))
        tampered = json.loads(json.dumps(bundle))
        tampered["experiment"]["metrics"] = {"total_return": "999"}
        self.assertFalse(verify_bundle_checksum(tampered))
        self.assertNotEqual(bundle_checksum(tampered), bundle["checksum"])

        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.exported"
        )
        self.assertEqual(audit.actor_id, self.owner.id)
        self.assertEqual(audit.target_id, str(experiment.id))
        self.assertEqual(audit.metadata["checksum"], bundle["checksum"])
        self.assertEqual(audit.metadata["kind"], "run")
        self.assertEqual(audit.metadata["runs"], 1)

    def test_preregistered_experiment_exports_without_runs(self):
        experiment, _ = pre_register_experiment(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            hypothesis="Planned only.",
            created_by=self.owner,
        )
        bundle = export_experiment_bundle(experiment)
        self.assertEqual(bundle["runs"], [])
        self.assertIsNone(bundle["experiment"]["run_id"])
        self.assertEqual(bundle["experiment"]["metrics"], {})
        self.assertIsNone(bundle["verification"])
        self.assertTrue(verify_bundle_checksum(bundle))

    def test_batch_bundle_lists_every_run_and_csv_renders_the_summary(self):
        batch = self.make_sweep(experiment_name="Sweep archive")
        execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        batch.refresh_from_db()
        experiment = Experiment.objects.get(workspace=self.workspace)
        bundle = export_experiment_bundle(experiment)

        self.assertEqual(bundle["kind"], "batch")
        self.assertEqual(bundle["experiment"]["batch_id"], str(batch.id))
        self.assertEqual(len(bundle["runs"]), 2)
        child_ids = set(
            str(pk) for pk in BacktestRun.objects.filter(batch_id=batch.id).values_list("id", flat=True)
        )
        self.assertEqual({item["run_id"] for item in bundle["runs"]}, child_ids)
        for item in bundle["runs"]:
            self.assertEqual(item["definition"]["parameters"].keys(), {"lookback"})
            self.assertTrue(item["fingerprint"])
        self.assertTrue(verify_bundle_checksum(bundle))
        self.assertEqual(bundle["experiment"]["metrics"], batch.metrics)

        from apps.backtesting.experiment_export import bundle_runs_csv

        reader = csv.DictReader(io.StringIO(bundle_runs_csv(bundle)))
        self.assertEqual(tuple(reader.fieldnames), CSV_COLUMNS)
        rows = list(reader)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["run_id"] for row in rows}, child_ids)
        self.assertEqual(
            {json.loads(row["parameters"])["lookback"] for row in rows}, {2, 3}
        )
        for row in rows:
            self.assertEqual(row["instrument_symbol"], "BTCUSDT")
            self.assertEqual(row["timeframe"], "1h")
            self.assertTrue(row["fingerprint"])
            self.assertTrue(row["data_hash"])
            self.assertTrue(row["engine_version"])
            self.assertNotEqual(row["total_return"], "")

    def test_orphaned_experiment_still_exports_its_snapshot(self):
        run = self.make_run()
        experiment = self.register_run(run, name="Orphan archive")
        experiment.refresh_from_db()
        stored_metrics = dict(experiment.metrics)
        BacktestRun.objects.filter(pk=run.pk).delete()
        experiment.refresh_from_db()
        self.assertIsNone(experiment.run_id)
        bundle = export_experiment_bundle(experiment)
        self.assertEqual(bundle["runs"], [])
        self.assertIsNone(bundle["experiment"]["run_id"])
        self.assertEqual(bundle["experiment"]["metrics"], stored_metrics)
        self.assertTrue(verify_bundle_checksum(bundle))


class ExperimentExportApiTests(ExportRetentionTestCase):
    def export_url(self, experiment):
        return (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
            f"{experiment.id}/export/"
        )

    def test_owner_downloads_json_bundle_and_csv(self):
        experiment = self.register_run(name="API archive")
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.export_url(experiment))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/json; charset=utf-8")
        self.assertIn(
            f'filename="experiment-{experiment.fingerprint[:12]}-{experiment.id}.json"',
            response["Content-Disposition"],
        )
        bundle = json.loads(response.content.decode("utf-8"))
        self.assertTrue(verify_bundle_checksum(bundle))
        self.assertEqual(response["X-Aegis-Bundle-Checksum"], bundle["checksum"])
        self.assertEqual(bundle["experiment"]["id"], str(experiment.id))
        self.assertEqual(len(bundle["runs"]), 1)

        csv_response = self.client.get(self.export_url(experiment), {"format": "csv"})
        self.assertEqual(csv_response.status_code, status.HTTP_200_OK)
        self.assertEqual(csv_response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(".csv", csv_response["Content-Disposition"])
        rows = list(csv.DictReader(io.StringIO(csv_response.content.decode("utf-8"))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["run_id"], bundle["runs"][0]["run_id"])

        bad = self.client.get(self.export_url(experiment), {"format": "xml"})
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        exports = AuditLog.objects.filter(
            workspace=self.workspace, action="experiment.exported"
        )
        self.assertEqual(exports.count(), 2)

    def test_viewer_can_export_and_non_member_gets_404(self):
        experiment = self.register_run(name="Viewer archive")
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.export_url(experiment))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.exported"
        )
        self.assertEqual(audit.actor_id, self.viewer.id)

        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(self.export_url(experiment)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.get(
                f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"
                f"{uuid.uuid4()}/export/"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class ExportExperimentCommandTests(ExportRetentionTestCase):
    def test_command_writes_json_bundle_and_embeds_fresh_verification(self):
        run = self.make_run()
        experiment = self.register_run(run, name="Command archive")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "bundle.json"
            with patch(
                "apps.backtesting.tasks.get_runner",
                return_value=FakeStrategyRunner(signals=SIGNALS),
            ):
                call_command(
                    "export_experiment",
                    str(experiment.id),
                    "--verify",
                    "--output",
                    str(target),
                    stdout=io.StringIO(),
                )
            bundle = json.loads(target.read_text(encoding="utf-8"))
            self.assertTrue(verify_bundle_checksum(bundle))
            self.assertEqual(bundle["experiment"]["id"], str(experiment.id))
            self.assertTrue(bundle["verification"]["reproducible"])
            self.assertEqual(len(bundle["runs"]), 1)

            directory = Path(tmp) / "archives"
            directory.mkdir()
            call_command(
                "export_experiment",
                str(experiment.id),
                "--format",
                "csv",
                "--output",
                str(directory),
                stdout=io.StringIO(),
            )
            files = list(directory.glob("*.csv"))
            self.assertEqual(len(files), 1)
            self.assertEqual(
                files[0].name,
                f"experiment-{experiment.fingerprint[:12]}-{experiment.id}.csv",
            )
            rows = list(
                csv.DictReader(io.StringIO(files[0].read_text(encoding="utf-8")))
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["run_id"], str(run.id))

    def test_command_prints_to_stdout_and_rejects_bad_ids(self):
        experiment = self.register_run(name="Stdout archive")
        out = io.StringIO()
        call_command("export_experiment", str(experiment.id), stdout=out)
        bundle = json.loads(out.getvalue())
        self.assertEqual(bundle["experiment"]["id"], str(experiment.id))
        self.assertTrue(verify_bundle_checksum(bundle))

        with self.assertRaisesMessage(CommandError, "must be a UUID"):
            call_command("export_experiment", "not-a-uuid", stdout=io.StringIO())
        with self.assertRaisesMessage(CommandError, "was not found"):
            call_command("export_experiment", str(uuid.uuid4()), stdout=io.StringIO())


class RetentionPolicyTests(ExportRetentionTestCase):
    @override_settings(BACKTEST_RUN_RETENTION_DAYS=0)
    def test_run_pruning_is_off_by_default(self):
        run = self.make_run()
        self.age_run(run, 400)
        self.assertEqual(prune_old_backtest_runs(), 0)
        self.assertTrue(BacktestRun.objects.filter(pk=run.pk).exists())

    @override_settings(BACKTEST_RUN_RETENTION_DAYS=30)
    def test_old_unpinned_runs_are_pruned_and_pinned_runs_are_protected(self):
        pinned_run = self.make_run()
        experiment = self.register_run(pinned_run, name="Pinned")
        unpinned_run = self.make_run()
        pending_run = self.make_run(complete=False)
        self.age_run(pinned_run, 100)
        self.age_run(unpinned_run, 100)
        self.age_run(pending_run, 100)

        self.assertEqual(prune_old_backtest_runs(dry_run=True), 1)
        self.assertEqual(BacktestRun.objects.count(), 3)
        self.assertEqual(prune_old_backtest_runs(), 1)
        self.assertTrue(BacktestRun.objects.filter(pk=pinned_run.pk).exists())
        self.assertTrue(BacktestRun.objects.filter(pk=pending_run.pk).exists())
        self.assertFalse(BacktestRun.objects.filter(pk=unpinned_run.pk).exists())

        audit = AuditLog.objects.get(
            workspace=self.workspace, action="backtest.runs_pruned"
        )
        self.assertEqual(audit.metadata["count"], 1)
        self.assertEqual(audit.metadata["retention_days"], 30)

        # The pinned experiment still verifies after exploratory runs are gone.
        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        self.assertTrue(result["reproducible"], result)

    @override_settings(BACKTEST_RUN_RETENTION_DAYS=30)
    def test_batch_pinned_runs_stay_until_the_batch_experiment_is_pruned(self):
        batch = self.make_sweep()
        execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        experiment = Experiment.objects.get(workspace=self.workspace)
        runs = list(BacktestRun.objects.filter(batch_id=batch.id))
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.age_run(run, 100)

        self.assertEqual(prune_old_backtest_runs(), 0)
        self.assertEqual(BacktestRun.objects.filter(batch_id=batch.id).count(), 2)

        with override_settings(EXPERIMENT_RETENTION_DAYS=30):
            self.age_experiment(experiment, 100)
            self.assertEqual(prune_old_experiments(), 1)
        self.assertFalse(Experiment.objects.filter(pk=experiment.pk).exists())
        self.assertEqual(prune_old_backtest_runs(), 2)
        self.assertEqual(BacktestRun.objects.filter(batch_id=batch.id).count(), 0)

    @override_settings(EXPERIMENT_RETENTION_DAYS=0)
    def test_experiment_pruning_is_off_by_default(self):
        experiment = self.register_run(name="Kept forever")
        self.age_experiment(experiment, 4000)
        self.assertEqual(prune_old_experiments(), 0)
        self.assertTrue(Experiment.objects.filter(pk=experiment.pk).exists())

    @override_settings(EXPERIMENT_RETENTION_DAYS=180)
    def test_old_experiments_are_pruned_per_workspace_with_audit(self):
        old = self.register_run(name="Old")
        recent = self.register_run(
            self.make_run(parameters={"lookback": 3}), name="Recent"
        )
        self.assertNotEqual(old.pk, recent.pk)
        self.age_experiment(old, 400)

        stranger = User.objects.create_user(email="stranger@example.com")
        other_ws = create_workspace(name="Other", owner=stranger)
        other_strategy = create_strategy(
            workspace=other_ws, name="Other momentum", created_by=stranger
        )
        other_version = add_strategy_version(
            strategy=other_strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=stranger,
        )
        other_run = create_backtest_run(
            workspace=other_ws,
            strategy_version=other_version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            created_by=stranger,
        )
        other_run = execute_backtest_run(
            other_run.id, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        other_experiment, _ = register_experiment(
            workspace=other_ws, run=other_run, created_by=stranger
        )
        self.age_experiment(other_experiment, 400)

        self.assertEqual(prune_old_experiments(dry_run=True), 2)
        self.assertEqual(Experiment.objects.count(), 3)
        self.assertEqual(prune_old_experiments(), 2)
        self.assertEqual(Experiment.objects.count(), 1)
        self.assertTrue(Experiment.objects.filter(pk=recent.pk).exists())

        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.pruned"
        )
        self.assertEqual(audit.metadata["count"], 1)
        self.assertEqual(audit.metadata["retention_days"], 180)
        other_audit = AuditLog.objects.get(
            workspace=other_ws, action="experiment.pruned"
        )
        self.assertEqual(other_audit.metadata["count"], 1)
        # Pruning an experiment leaves its pinned run alone; only the
        # experiment was deleted, the run becomes eligible on the next pass.
        self.assertTrue(BacktestRun.objects.filter(pk=other_run.pk).exists())

    def test_invalid_or_non_positive_windows_do_not_prune(self):
        experiment = self.register_run(name="Safe")
        self.age_experiment(experiment, 4000)
        self.assertEqual(prune_old_experiments(retention_days=0), 0)
        self.assertEqual(prune_old_experiments(retention_days=-5), 0)
        self.assertEqual(prune_old_experiments(retention_days="bad"), 0)
        self.assertEqual(prune_old_backtest_runs(retention_days="bad"), 0)
        with override_settings(EXPERIMENT_RETENTION_DAYS="not-a-number"):
            self.assertEqual(prune_old_experiments(), 0)
        with override_settings(BACKTEST_RUN_RETENTION_DAYS="bad"):
            self.assertEqual(prune_old_backtest_runs(), 0)
        self.assertTrue(Experiment.objects.filter(pk=experiment.pk).exists())

    @override_settings(EXPERIMENT_RETENTION_DAYS=180, BACKTEST_RUN_RETENTION_DAYS=30)
    def test_data_retention_pass_includes_experiments_and_runs(self):
        kept_experiment = self.register_run(name="Pinned recent")
        kept_run = BacktestRun.objects.get(pk=kept_experiment.run_id)
        self.age_run(kept_run, 100)

        expired_experiment = self.register_run(
            self.make_run(parameters={"lookback": 4}), name="Expired"
        )
        self.assertNotEqual(kept_experiment.pk, expired_experiment.pk)
        expired_run = BacktestRun.objects.get(pk=expired_experiment.run_id)
        self.age_run(expired_run, 100)
        self.age_experiment(expired_experiment, 400)

        loose_run = self.make_run()
        self.age_run(loose_run, 100)

        deleted = run_data_retention()

        self.assertEqual(deleted, 3)
        self.assertTrue(Experiment.objects.filter(pk=kept_experiment.pk).exists())
        self.assertTrue(BacktestRun.objects.filter(pk=kept_run.pk).exists())
        self.assertFalse(Experiment.objects.filter(pk=expired_experiment.pk).exists())
        self.assertFalse(BacktestRun.objects.filter(pk=expired_run.pk).exists())
        self.assertFalse(BacktestRun.objects.filter(pk=loose_run.pk).exists())
        self.assertEqual(
            AuditLog.objects.get(
                workspace=self.workspace, action="backtest.runs_pruned"
            ).metadata["count"],
            2,
        )