"""Tests for pre-registered and batch-level experiments (ADR 0087)."""

import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.batches import (
    create_parameter_sweep,
    create_walk_forward,
    execute_backtest_batch,
)
from apps.backtesting.experiments import (
    attach_experiment_run,
    batch_fingerprint,
    experiment_fingerprint,
    pre_register_experiment,
    register_batch_experiment,
    register_experiment,
    verify_experiment,
)
from apps.backtesting.models import BacktestBatch, BacktestRun, Experiment
from apps.backtesting.services import create_backtest_run, execute_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace

SIGNALS = [1, 1, 1, 1]


class ExperimentPreregistrationTestCase(TestCase):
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

    def planned_kwargs(self, **overrides):
        kwargs = {
            "workspace": self.workspace,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "start": self.start,
            "end": self.end,
            "initial_capital": Decimal("1000"),
            "fee_rate": Decimal("0"),
            "slippage_bps": Decimal("0"),
        }
        kwargs.update(overrides)
        return kwargs

    def pre_register(self, **overrides):
        return pre_register_experiment(
            **self.planned_kwargs(**overrides), created_by=self.owner
        )

    def make_run(self, *, parameters=None, signals=None, complete=True):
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
            self.assertEqual(run.status, BacktestRun.Status.COMPLETED)
        return run

    def register(self, run, **kwargs):
        return register_experiment(
            workspace=self.workspace, run=run, created_by=self.owner, **kwargs
        )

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


class PreRegistrationTests(ExperimentPreregistrationTestCase):
    def test_pre_register_pins_planned_definition_without_a_run(self):
        experiment, created = self.pre_register(
            name="Planned momentum", hypothesis="Trend persists."
        )
        self.assertTrue(created)
        self.assertEqual(BacktestRun.objects.count(), 0)
        experiment.refresh_from_db()
        self.assertEqual(experiment.kind, Experiment.Kind.RUN)
        self.assertIsNone(experiment.run_id)
        self.assertIsNone(experiment.batch_id)
        self.assertEqual(experiment.metrics, {})
        self.assertEqual(experiment.name, "Planned momentum")
        self.assertEqual(experiment.hypothesis, "Trend persists.")
        self.assertEqual(experiment.definition["strategy_name"], "Momentum")
        self.assertEqual(experiment.definition["instrument_symbol"], "BTCUSDT")
        self.assertTrue(experiment.data_hash)
        self.assertEqual(experiment.definition["data_hash"], experiment.data_hash)
        self.assertTrue(experiment.engine_version)
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.pre_registered"
        )
        self.assertEqual(audit.metadata["fingerprint"], experiment.fingerprint)
        self.assertEqual(audit.metadata["kind"], "run")

        run = self.make_run()
        self.assertEqual(experiment_fingerprint(run), experiment.fingerprint)
        self.assertEqual(experiment.definition["data_hash"], run.data_hash)

    def test_pre_register_is_idempotent_and_parameters_change_identity(self):
        first, created = self.pre_register(name="First", hypothesis="One.")
        self.assertTrue(created)
        again, created_again = self.pre_register(
            name="Renamed", hypothesis="Two."
        )
        self.assertFalse(created_again)
        self.assertEqual(again.id, first.id)
        self.assertEqual(again.name, "First")
        self.assertEqual(again.hypothesis, "One.")
        self.assertEqual(Experiment.objects.count(), 1)

        other, created_other = self.pre_register(
            parameters={"lookback": 3}, name="Three"
        )
        self.assertTrue(created_other)
        self.assertNotEqual(other.id, first.id)
        self.assertNotEqual(other.fingerprint, first.fingerprint)
        self.assertEqual(Experiment.objects.count(), 2)

    def test_pre_register_validates_the_request(self):
        with self.assertRaises(ValidationError) as raised:
            self.pre_register(
                start=datetime(2030, 1, 1, tzinfo=dt_timezone.utc),
                end=datetime(2030, 1, 2, tzinfo=dt_timezone.utc),
            )
        self.assertIn("candles", raised.exception.message_dict)

        with self.assertRaises(ValidationError) as raised:
            self.pre_register(name="x" * 161)
        self.assertIn("name", raised.exception.message_dict)

        stranger = User.objects.create_user(email="stranger@example.com")
        other_ws = create_workspace(name="Other", owner=stranger)
        other_strategy = create_strategy(
            workspace=other_ws, name="Other", created_by=stranger
        )
        other_version = add_strategy_version(
            strategy=other_strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={},
            created_by=stranger,
        )
        with self.assertRaises(ValidationError) as raised:
            self.pre_register(strategy_version=other_version)
        self.assertIn("strategy_version", raised.exception.message_dict)
        self.assertEqual(Experiment.objects.count(), 0)

    def test_completed_run_attaches_to_pre_registered_experiment(self):
        experiment, _ = self.pre_register(
            name="Pinned before results", hypothesis="H."
        )
        run = self.make_run()
        # PostgreSQL jsonb can normalise an integral float metric to an
        # integer, so compare against the metrics as stored by the database.
        run.refresh_from_db()
        attached, created = self.register(run)
        self.assertFalse(created)
        self.assertEqual(attached.id, experiment.id)
        attached.refresh_from_db()
        self.assertEqual(attached.run_id, run.id)
        self.assertEqual(attached.metrics, run.metrics)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="experiment.registered"
            ).count(),
            0,
        )
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.run_attached"
        )
        self.assertEqual(audit.metadata["run_id"], str(run.id))
        self.assertEqual(audit.metadata["fingerprint"], experiment.fingerprint)

        # An equivalent rerun leaves the pinned run and result untouched.
        equivalent = self.make_run()
        again, created_again = self.register(equivalent)
        self.assertFalse(created_again)
        self.assertEqual(again.run_id, run.id)

        result = verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        self.assertTrue(result["reproducible"], result)
        self.assertEqual(result["kind"], "run")

    def test_attach_rejects_mismatched_incomplete_and_foreign_runs(self):
        experiment, _ = self.pre_register(parameters={"lookback": 2})
        mismatched = self.make_run(parameters={"lookback": 3})
        with self.assertRaisesMessage(ValidationError, "does not match"):
            attach_experiment_run(experiment=experiment, run=mismatched)

        pending = self.make_run(parameters={"lookback": 2}, complete=False)
        with self.assertRaisesMessage(
            ValidationError, "Only a completed backtest can be attached"
        ):
            attach_experiment_run(experiment=experiment, run=pending)

        stranger = User.objects.create_user(email="stranger@example.com")
        other_ws = create_workspace(name="Other", owner=stranger)
        other_strategy = create_strategy(
            workspace=other_ws, name="Other", created_by=stranger
        )
        other_version = add_strategy_version(
            strategy=other_strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=stranger,
        )
        foreign = create_backtest_run(
            workspace=other_ws,
            strategy_version=other_version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            parameters={"lookback": 2},
            created_by=stranger,
        )
        foreign = execute_backtest_run(
            foreign.id, runner=FakeStrategyRunner(signals=SIGNALS)
        )
        with self.assertRaisesMessage(ValidationError, "must belong to this workspace"):
            attach_experiment_run(experiment=experiment, run=foreign)

        experiment.refresh_from_db()
        self.assertIsNone(experiment.run_id)
        self.assertEqual(experiment.metrics, {})
        self.assertFalse(
            AuditLog.objects.filter(
                workspace=self.workspace, action="experiment.run_attached"
            ).exists()
        )

    def test_pre_registration_pins_the_candle_data_hash(self):
        experiment, _ = self.pre_register()
        last = (
            Candle.objects.filter(instrument=self.instrument)
            .order_by("-timestamp")
            .first()
        )
        last.close = Decimal("120")
        last.high = Decimal("120")
        last.save()
        run = self.make_run()
        self.assertNotEqual(experiment_fingerprint(run), experiment.fingerprint)

        fresh, created = self.register(run, name="After repair")
        self.assertTrue(created)
        self.assertNotEqual(fresh.id, experiment.id)
        self.assertEqual(fresh.run_id, run.id)
        experiment.refresh_from_db()
        self.assertIsNone(experiment.run_id)


class BatchExperimentTests(ExperimentPreregistrationTestCase):
    def test_sweep_pins_batch_experiment_before_results_and_syncs_on_completion(self):
        batch = self.make_sweep(
            experiment_name="Lookback sweep", hypothesis="Short lookback wins."
        )
        experiment = Experiment.objects.get(workspace=self.workspace)
        self.assertEqual(experiment.kind, Experiment.Kind.BATCH)
        self.assertEqual(experiment.batch_id, batch.id)
        self.assertEqual(experiment.name, "Lookback sweep")
        self.assertEqual(experiment.hypothesis, "Short lookback wins.")
        self.assertIsNone(experiment.run_id)
        self.assertEqual(experiment.metrics, {})
        self.assertEqual(batch.status, BacktestBatch.Status.PENDING)
        self.assertEqual(experiment.definition["kind"], "batch")
        self.assertEqual(experiment.definition["batch_kind"], "sweep")
        self.assertEqual(len(experiment.definition["runs"]), 2)
        self.assertEqual(experiment.fingerprint, batch_fingerprint(batch))
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="experiment.pre_registered"
            ).exists()
        )

        pending = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertFalse(pending["reproducible"])
        self.assertFalse(pending["run_available"])
        self.assertIsNone(pending["matched"])
        self.assertIn("no completed runs", pending["reason"])
        self.assertEqual(pending["kind"], "batch")
        self.assertEqual(pending["batch_id"], str(batch.id))

        completed = execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        self.assertEqual(completed.status, BacktestBatch.Status.COMPLETED)
        experiment.refresh_from_db()
        self.assertEqual(experiment.metrics, completed.metrics)
        self.assertEqual(len(experiment.metrics["runs"]), 2)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="experiment.results_recorded"
            ).exists()
        )

        result = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertTrue(result["reproducible"], result)
        self.assertTrue(result["matched"])
        self.assertEqual(result["kind"], "batch")
        self.assertEqual(result["batch_id"], str(batch.id))
        self.assertEqual(len(result["runs"]), 2)
        self.assertTrue(all(item["matched"] for item in result["runs"]))
        self.assertEqual(result["rerun_metrics"], experiment.metrics)
        self.assertEqual(result["reason"], "")

    def test_walkforward_batch_is_pinned_and_deduplicated(self):
        batch = create_walk_forward(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            parameter_grid={"lookback": [2]},
            train_bars=2,
            test_bars=2,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            hypothesis="Walk forward holds.",
            created_by=self.owner,
        )
        experiment = Experiment.objects.get(workspace=self.workspace)
        self.assertEqual(experiment.kind, Experiment.Kind.BATCH)
        self.assertEqual(experiment.definition["batch_kind"], "walkforward")
        self.assertEqual(len(experiment.definition["runs"]), batch.total_runs)
        self.assertEqual(batch.total_runs, 2)
        self.assertIn("Walk-forward", experiment.name)
        self.assertEqual(experiment.hypothesis, "Walk forward holds.")

        again, created = register_batch_experiment(
            workspace=self.workspace,
            batch=batch,
            name="Other",
            hypothesis="Ignored.",
            created_by=self.owner,
        )
        self.assertFalse(created)
        self.assertEqual(again.id, experiment.id)
        self.assertEqual(again.name, experiment.name)

        second = create_walk_forward(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            parameter_grid={"lookback": [2]},
            train_bars=2,
            test_bars=2,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            created_by=self.owner,
        )
        self.assertEqual(batch_fingerprint(second), experiment.fingerprint)
        self.assertEqual(Experiment.objects.filter(workspace=self.workspace).count(), 1)

        completed = execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        self.assertEqual(completed.status, BacktestBatch.Status.COMPLETED)
        experiment.refresh_from_db()
        self.assertEqual(experiment.metrics, completed.metrics)
        self.assertIn("folds", experiment.metrics)
        result = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertTrue(result["reproducible"], result)

    def test_batch_verification_detects_result_and_parameter_changes(self):
        batch = self.make_sweep()
        execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        experiment = Experiment.objects.get(workspace=self.workspace)
        runs = list(BacktestRun.objects.filter(batch_id=batch.id).order_by("created_at", "id"))

        BacktestRun.objects.filter(pk=runs[0].pk).update(metrics={"total_return": "9"})
        tampered = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertFalse(tampered["reproducible"])
        self.assertFalse(tampered["matched"])
        self.assertFalse(tampered["definition_changed"])
        self.assertIn("metrics", tampered["changed_fields"])
        by_run = {item["run_id"]: item for item in tampered["runs"]}
        self.assertFalse(by_run[str(runs[0].id)]["matched"])
        self.assertTrue(by_run[str(runs[1].id)]["matched"])

        BacktestRun.objects.filter(pk=runs[0].pk).update(parameters={"lookback": 99})
        changed = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertFalse(changed["reproducible"])
        self.assertTrue(changed["definition_changed"])
        self.assertIn("no longer matches the registered definition", changed["reason"])

    def test_batch_verification_detects_changed_candle_data(self):
        batch = self.make_sweep()
        execute_backtest_batch(batch.id, runner=FakeStrategyRunner())
        experiment = Experiment.objects.get(workspace=self.workspace)
        last = (
            Candle.objects.filter(instrument=self.instrument)
            .order_by("-timestamp")
            .first()
        )
        last.close = Decimal("120")
        last.high = Decimal("120")
        last.save()
        result = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertFalse(result["reproducible"])
        self.assertTrue(result["data_changed"])
        self.assertFalse(result["definition_changed"])
        self.assertIn("candle data changed", result["reason"])
        self.assertTrue(all(item["data_changed"] for item in result["runs"]))

    def test_batch_verification_reports_missing_batch(self):
        batch = self.make_sweep()
        experiment = Experiment.objects.get(workspace=self.workspace)
        batch.delete()
        experiment.refresh_from_db()
        self.assertIsNone(experiment.batch_id)
        result = verify_experiment(experiment, runner=FakeStrategyRunner())
        self.assertFalse(result["reproducible"])
        self.assertFalse(result["run_available"])
        self.assertIsNone(result["matched"])
        self.assertEqual(
            result["reason"], "The pinned backtest batch no longer exists."
        )
        self.assertEqual(result["stored_metrics"], experiment.metrics)

    def test_register_batch_experiment_validates_workspace_and_runs(self):
        batch = self.make_sweep()
        stranger = User.objects.create_user(email="stranger@example.com")
        other_ws = create_workspace(name="Other", owner=stranger)
        with self.assertRaises(ValidationError) as raised:
            register_batch_experiment(
                workspace=other_ws, batch=batch, created_by=stranger
            )
        self.assertIn("batch_id", raised.exception.message_dict)

        empty = BacktestBatch.objects.create(
            workspace=self.workspace,
            kind=BacktestBatch.Kind.SWEEP,
            total_runs=0,
            created_by=self.owner,
        )
        with self.assertRaisesMessage(ValidationError, "no runs to pin"):
            register_batch_experiment(
                workspace=self.workspace, batch=empty, created_by=self.owner
            )

        BacktestRun.objects.filter(batch_id=batch.id).update(data_hash="")
        with self.assertRaisesMessage(ValidationError, "data hash"):
            register_batch_experiment(
                workspace=self.workspace, batch=batch, created_by=self.owner
            )


class ExperimentPreregistrationApiTests(ExperimentPreregistrationTestCase):
    def experiments_url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"

    def submission(self, **overrides):
        payload = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }
        payload.update(overrides)
        return payload

    def test_pre_register_attach_and_register_over_api(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(
            f"{self.experiments_url()}pre-register/",
            self.submission(hypothesis="Planned over API."),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        data = response.json()
        self.assertTrue(data["created"])
        self.assertEqual(data["kind"], "run")
        self.assertEqual(data["state"], "pre_registered")
        self.assertIsNone(data["run_id"])
        self.assertEqual(data["metrics"], {})
        experiment_id = data["id"]

        # Pre-registering the same request again returns the same record.
        response = self.client.post(
            f"{self.experiments_url()}pre-register/",
            self.submission(name="Ignored"),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.json()["created"])
        self.assertEqual(response.json()["id"], experiment_id)

        run = self.make_run()
        attached = self.client.post(
            f"{self.experiments_url()}{experiment_id}/attach/",
            {"run_id": str(run.id)},
            format="json",
        )
        self.assertEqual(attached.status_code, status.HTTP_200_OK, attached.data)
        self.assertTrue(attached.json()["attached"])
        self.assertEqual(attached.json()["run_id"], str(run.id))
        self.assertEqual(attached.json()["state"], "registered")

        detail = self.client.get(f"{self.experiments_url()}{experiment_id}/")
        self.assertTrue(detail.json()["metrics"])

        # Registering the completed run by run_id is idempotent and keeps the
        # pre-registered name and hypothesis.
        registered = self.client.post(
            self.experiments_url(), {"run_id": str(run.id), "name": "Renamed"},
            format="json",
        )
        self.assertEqual(registered.status_code, status.HTTP_200_OK)
        self.assertFalse(registered.json()["created"])
        self.assertEqual(registered.json()["id"], experiment_id)
        self.assertIn("Momentum v1", registered.json()["name"])
        self.assertEqual(registered.json()["hypothesis"], "Planned over API.")

    def test_attach_rejects_a_run_that_does_not_match_the_definition(self):
        self.client.force_authenticate(user=self.owner)
        experiment, _ = self.pre_register(parameters={"lookback": 2})
        run = self.make_run(parameters={"lookback": 3})
        response = self.client.post(
            f"{self.experiments_url()}{experiment.id}/attach/",
            {"run_id": str(run.id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("does not match", str(response.data))
        missing = self.client.post(
            f"{self.experiments_url()}{experiment.id}/attach/",
            {"run_id": str(uuid.uuid4())},
            format="json",
        )
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)

    def test_sweep_submission_pins_batch_experiment_and_registers_by_batch_id(self):
        self.client.force_authenticate(user=self.owner)
        sweeps_url = f"/api/v1/workspaces/{self.workspace.id}/backtests/sweeps/"
        with patch("apps.backtesting.views.enqueue_batch") as enqueue:
            response = self.client.post(
                sweeps_url,
                self.submission(
                    parameter_grid={"lookback": [2, 3]},
                    experiment_name="API sweep",
                    hypothesis="Batch experiment.",
                ),
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        batch_id = response.json()["id"]
        enqueue.assert_called_once()
        experiment = Experiment.objects.get(workspace=self.workspace)
        self.assertEqual(experiment.kind, Experiment.Kind.BATCH)
        self.assertEqual(experiment.hypothesis, "Batch experiment.")
        self.assertEqual(experiment.name, "API sweep")
        self.assertEqual(experiment.batch_id, uuid.UUID(batch_id))

        registered = self.client.post(
            self.experiments_url(), {"batch_id": batch_id}, format="json"
        )
        self.assertEqual(registered.status_code, status.HTTP_200_OK, registered.data)
        self.assertFalse(registered.json()["created"])
        self.assertEqual(registered.json()["id"], str(experiment.id))
        self.assertEqual(registered.json()["kind"], "batch")
        self.assertEqual(registered.json()["state"], "pre_registered")
        self.assertEqual(len(registered.json()["definition"]["runs"]), 2)

        listed = self.client.get(self.experiments_url())
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listed.json()), 1)
        self.assertEqual(listed.json()[0]["batch_id"], batch_id)

    def test_register_payload_must_name_exactly_one_target(self):
        self.client.force_authenticate(user=self.owner)
        batch = self.make_sweep()
        run = self.make_run()
        both = self.client.post(
            self.experiments_url(),
            {"run_id": str(run.id), "batch_id": str(batch.id)},
            format="json",
        )
        self.assertEqual(both.status_code, status.HTTP_400_BAD_REQUEST)
        neither = self.client.post(self.experiments_url(), {}, format="json")
        self.assertEqual(neither.status_code, status.HTTP_400_BAD_REQUEST)
        missing_batch = self.client.post(
            self.experiments_url(), {"batch_id": str(uuid.uuid4())}, format="json"
        )
        self.assertEqual(missing_batch.status_code, status.HTTP_404_NOT_FOUND)
        experiments = self.client.get(self.experiments_url()).json()
        self.assertEqual(len(experiments), 1)
        self.assertEqual(experiments[0]["kind"], "batch")

    def test_viewer_cannot_pre_register_attach_or_register_a_batch(self):
        experiment, _ = self.pre_register()
        run = self.make_run()
        batch = self.make_sweep()
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(
            self.client.post(
                f"{self.experiments_url()}pre-register/",
                self.submission(),
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                f"{self.experiments_url()}{experiment.id}/attach/",
                {"run_id": str(run.id)},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                self.experiments_url(), {"batch_id": str(batch.id)}, format="json"
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(self.experiments_url()).status_code,
            status.HTTP_200_OK,
        )
        experiment.refresh_from_db()
        self.assertIsNone(experiment.run_id)

        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.post(
                f"{self.experiments_url()}pre-register/",
                self.submission(),
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                f"{self.experiments_url()}{experiment.id}/attach/",
                {"run_id": str(run.id)},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )