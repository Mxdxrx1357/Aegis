"""Tests for the research experiment registry (P2, ADR 0083)."""

import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.experiments import (
    experiment_definition,
    experiment_fingerprint,
    register_experiment,
    verify_experiment,
)
from apps.backtesting.models import BacktestRun, Experiment
from apps.backtesting.services import (
    _normalize_metrics,
    create_backtest_run,
    execute_backtest_run,
)
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace

SIGNALS = [1, 1, 1, 1]


class ExperimentRegistryTestCase(TestCase):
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

    def make_run(self, *, workspace=None, parameters=None, signals=None, complete=True):
        """Create (and by default complete) a run with its own batch id."""
        workspace = workspace or self.workspace
        run = create_backtest_run(
            workspace=workspace,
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


class ExperimentFingerprintTests(ExperimentRegistryTestCase):
    def test_fingerprint_is_deterministic_and_ignores_batch_id(self):
        first = self.make_run()
        second = self.make_run()
        self.assertNotEqual(first.batch_id, second.batch_id)
        self.assertNotEqual(first.id, second.id)
        fingerprint = experiment_fingerprint(first)
        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(int(fingerprint, 16) >= 0, True)
        self.assertEqual(experiment_fingerprint(first), fingerprint)
        self.assertEqual(experiment_fingerprint(second), fingerprint)

        definition = experiment_definition(first)
        self.assertEqual(definition["strategy_name"], "Momentum")
        self.assertEqual(definition["strategy_version"], 1)
        self.assertEqual(definition["instrument_symbol"], "BTCUSDT")
        self.assertEqual(definition["timeframe"], "1h")
        self.assertEqual(definition["initial_capital"], "1000")
        self.assertEqual(definition["data_hash"], first.data_hash)
        self.assertEqual(definition["engine_version"], first.engine_version)
        # Display-only fields and the batch are not part of the identity.
        self.assertNotIn("batch_id", definition)

    def test_fingerprint_changes_with_parameters_and_data(self):
        base = self.make_run(parameters={"lookback": 2})
        other_parameters = self.make_run(parameters={"lookback": 3})
        self.assertNotEqual(
            experiment_fingerprint(base), experiment_fingerprint(other_parameters)
        )

        last = (
            Candle.objects.filter(instrument=self.instrument)
            .order_by("-timestamp")
            .first()
        )
        last.close = Decimal("120")
        last.high = Decimal("120")
        last.save()
        after_data_change = self.make_run(parameters={"lookback": 2})
        self.assertNotEqual(base.data_hash, after_data_change.data_hash)
        self.assertNotEqual(
            experiment_fingerprint(base), experiment_fingerprint(after_data_change)
        )
        self.assertEqual(
            experiment_definition(after_data_change)["data_hash"],
            after_data_change.data_hash,
        )


class ExperimentRegistrationTests(ExperimentRegistryTestCase):
    def test_register_pins_definition_metrics_and_audits(self):
        run = self.make_run()
        experiment, created = self.register(
            run, name="Momentum on rising bar", hypothesis="Trend persists."
        )
        self.assertTrue(created)
        experiment.refresh_from_db()
        # Compare against the metrics as the active database stores them:
        # PostgreSQL jsonb can normalise an integral float metric to an
        # integer.
        run.refresh_from_db()
        self.assertEqual(experiment.workspace_id, self.workspace.id)
        self.assertEqual(experiment.name, "Momentum on rising bar")
        self.assertEqual(experiment.hypothesis, "Trend persists.")
        self.assertEqual(experiment.run_id, run.id)
        self.assertEqual(experiment.fingerprint, experiment_fingerprint(run))
        self.assertEqual(experiment.data_hash, run.data_hash)
        self.assertEqual(experiment.engine_version, run.engine_version)
        self.assertEqual(experiment.metrics, run.metrics)
        self.assertTrue(experiment.definition["data_hash"])
        self.assertEqual(experiment.created_by_id, self.owner.id)

        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.registered"
        )
        self.assertEqual(audit.target_type, "experiment")
        self.assertEqual(audit.target_id, str(experiment.id))
        self.assertEqual(audit.metadata["fingerprint"], experiment.fingerprint)
        self.assertEqual(audit.metadata["run_id"], str(run.id))
        self.assertEqual(audit.metadata["name"], "Momentum on rising bar")

    def test_register_uses_default_name_when_blank(self):
        run = self.make_run()
        experiment, created = self.register(run, name="   ")
        self.assertTrue(created)
        self.assertIn("Momentum v1", experiment.name)
        self.assertIn("BTCUSDT", experiment.name)

    def test_register_is_idempotent_for_same_and_equivalent_runs(self):
        run = self.make_run()
        equivalent = self.make_run()
        first, created = self.register(
            run, name="First name", hypothesis="First hypothesis."
        )
        self.assertTrue(created)

        again, created_again = self.register(run, name="Second name")
        self.assertFalse(created_again)
        self.assertEqual(again.id, first.id)

        equivalent_experiment, created_equivalent = self.register(
            equivalent, name="Another name", hypothesis="Ignored."
        )
        self.assertFalse(created_equivalent)
        self.assertEqual(equivalent_experiment.id, first.id)
        experiment = Experiment.objects.get(pk=first.pk)
        run.refresh_from_db()
        self.assertEqual(experiment.run_id, run.id)
        self.assertEqual(experiment.name, "First name")
        self.assertEqual(experiment.hypothesis, "First hypothesis.")
        self.assertEqual(experiment.metrics, run.metrics)
        self.assertEqual(Experiment.objects.count(), 1)
        self.assertEqual(
            AuditLog.objects.filter(
                workspace=self.workspace, action="experiment.registered"
            ).count(),
            1,
        )

    def test_register_validates_status_workspace_and_hashes(self):
        pending = self.make_run(complete=False)
        with self.assertRaises(ValidationError) as raised:
            self.register(pending)
        self.assertIn("run_id", raised.exception.message_dict)

        stranger = User.objects.create_user(email="stranger@example.com")
        other_workspace = create_workspace(name="Other", owner=stranger)
        with self.assertRaises(ValidationError) as raised:
            register_experiment(
                workspace=other_workspace, run=self.make_run(), created_by=stranger
            )
        self.assertIn("run_id", raised.exception.message_dict)

        run = self.make_run()
        BacktestRun.objects.filter(pk=run.pk).update(data_hash="", engine_version="")
        run.refresh_from_db()
        with self.assertRaises(ValidationError) as raised:
            self.register(run)
        self.assertIn("no data hash or engine version", str(raised.exception))

    def test_unique_fingerprint_is_enforced_per_workspace(self):
        run = self.make_run()
        experiment, _ = self.register(run)
        with self.assertRaises(IntegrityError):
            Experiment.objects.create(
                workspace=self.workspace,
                name="Duplicate",
                fingerprint=experiment.fingerprint,
                run=run,
            )


class ExperimentVerifyTests(ExperimentRegistryTestCase):
    def verify(self, experiment, signals=None):
        return verify_experiment(
            experiment, runner=FakeStrategyRunner(signals=signals or SIGNALS)
        )

    def test_verify_reproduces_identical_result(self):
        experiment, _ = self.register(self.make_run(), name="Stable")
        result = self.verify(experiment)
        self.assertTrue(result["reproducible"])
        self.assertTrue(result["run_available"])
        self.assertTrue(result["matched"])
        self.assertFalse(result["definition_changed"])
        self.assertEqual(result["changed_fields"], [])
        self.assertFalse(result["data_changed"])
        self.assertFalse(result["engine_changed"])
        self.assertEqual(result["reason"], "")
        # Normalise numbers so a PostgreSQL jsonb round-trip of an integral
        # float metric compares equal to the in-memory rerun value.
        self.assertEqual(
            _normalize_metrics(result["stored_metrics"]),
            _normalize_metrics(result["rerun_metrics"]),
        )
        self.assertEqual(result["fingerprint"], experiment.fingerprint)

        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="backtest.verified"
            ).exists()
        )
        audit = AuditLog.objects.get(
            workspace=self.workspace, action="experiment.verified"
        )
        self.assertEqual(audit.target_id, str(experiment.id))
        self.assertTrue(audit.metadata["reproducible"])
        self.assertTrue(audit.metadata["matched"])

    def test_verify_detects_changed_candle_data(self):
        experiment, _ = self.register(self.make_run(), name="Data repairs")
        last = (
            Candle.objects.filter(instrument=self.instrument)
            .order_by("-timestamp")
            .first()
        )
        last.close = Decimal("120")
        last.high = Decimal("120")
        last.save()
        result = self.verify(experiment)
        self.assertFalse(result["reproducible"])
        self.assertTrue(result["data_changed"])
        self.assertFalse(result["engine_changed"])
        self.assertFalse(result["definition_changed"])
        self.assertFalse(result["matched"])
        self.assertIn("data_changed", AuditLog.objects.get(
            workspace=self.workspace, action="experiment.verified"
        ).metadata)
        self.assertIn("candle data changed", result["reason"])

    def test_verify_detects_engine_version_change(self):
        experiment, _ = self.register(self.make_run(), name="Engine bump")
        BacktestRun.objects.filter(pk=experiment.run_id).update(
            engine_version="legacy-engine-0"
        )
        result = self.verify(experiment)
        self.assertFalse(result["reproducible"])
        self.assertTrue(result["engine_changed"])
        self.assertTrue(result["definition_changed"])
        self.assertTrue(result["matched"])
        self.assertEqual(result["stored_engine_version"], "legacy-engine-0")
        self.assertNotEqual(result["current_engine_version"], "legacy-engine-0")
        self.assertIn("engine version changed", result["reason"])
        self.assertIn(
            "no longer matches the registered definition", result["reason"]
        )

    def test_verify_detects_result_drift_without_input_change(self):
        experiment, _ = self.register(self.make_run(), name="Drifted result")
        BacktestRun.objects.filter(pk=experiment.run_id).update(
            metrics={"tampered": 1}
        )
        result = self.verify(experiment)
        self.assertFalse(result["reproducible"])
        self.assertFalse(result["matched"])
        self.assertEqual(result["changed_fields"], ["metrics"])
        self.assertFalse(result["data_changed"])
        self.assertFalse(result["engine_changed"])
        self.assertFalse(result["definition_changed"])
        self.assertEqual(result["stored_metrics"], {"tampered": 1})
        self.assertIn("rerun differs in metrics", result["reason"])
        # The registry snapshot keeps the metrics captured at registration.
        experiment.refresh_from_db()
        self.assertNotEqual(experiment.metrics, {"tampered": 1})

    def test_verify_detects_a_different_strategy_runner(self):
        experiment, _ = self.register(self.make_run(), name="Runner change")
        result = self.verify(experiment, signals=[0, 0, 0, 0])
        self.assertFalse(result["reproducible"])
        self.assertFalse(result["matched"])
        self.assertIn("equity_curve", result["changed_fields"])
        self.assertIn("trades", result["changed_fields"])

    def test_verify_reports_missing_pinned_run(self):
        experiment, _ = self.register(self.make_run(), name="Orphaned")
        BacktestRun.objects.filter(pk=experiment.run_id).delete()
        experiment.refresh_from_db()
        self.assertIsNone(experiment.run_id)
        result = self.verify(experiment)
        self.assertFalse(result["reproducible"])
        self.assertFalse(result["run_available"])
        self.assertIsNone(result["matched"])
        self.assertEqual(result["reason"], "The pinned backtest run no longer exists.")
        self.assertEqual(result["stored_metrics"], experiment.metrics)
        self.assertIsNone(result["rerun_metrics"])
        self.assertFalse(
            AuditLog.objects.get(
                workspace=self.workspace, action="experiment.verified"
            ).metadata["run_available"]
        )


class ExperimentApiTests(ExperimentRegistryTestCase):
    def experiments_url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/backtests/experiments/"

    def test_register_list_detail_and_verify_over_api(self):
        run = self.make_run()
        self.client.force_authenticate(user=self.owner)
        payload = {
            "run_id": str(run.id),
            "name": "API experiment",
            "hypothesis": "A rising bar keeps rising.",
        }
        response = self.client.post(self.experiments_url(), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertTrue(data["created"])
        self.assertEqual(data["name"], "API experiment")
        self.assertEqual(data["run_id"], str(run.id))
        self.assertEqual(data["fingerprint"], experiment_fingerprint(run))
        experiment_id = data["id"]

        # Registering again (or an equivalent run) returns the existing record.
        response = self.client.post(
            self.experiments_url(),
            {"run_id": str(self.make_run().id), "name": "Renamed"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.json()["created"])
        self.assertEqual(response.json()["id"], experiment_id)
        self.assertEqual(response.json()["name"], "API experiment")

        listed = self.client.get(self.experiments_url())
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listed.json()), 1)
        self.assertEqual(listed.json()[0]["hypothesis"], "A rising bar keeps rising.")

        detail = self.client.get(f"{self.experiments_url()}{experiment_id}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.json()["definition"]["instrument_symbol"], "BTCUSDT")
        self.assertTrue(detail.json()["metrics"])

        with patch(
            "apps.backtesting.tasks.get_runner",
            return_value=FakeStrategyRunner(signals=SIGNALS),
        ):
            verified = self.client.post(
                f"{self.experiments_url()}{experiment_id}/verify/"
            )
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.assertTrue(verified.json()["reproducible"])
        self.assertTrue(verified.json()["matched"])
        self.assertEqual(
            Experiment.objects.get(pk=experiment_id).created_by_id, self.owner.id
        )

    def test_viewer_can_read_but_cannot_register_or_verify(self):
        run = self.make_run()
        self.client.force_authenticate(user=self.viewer)
        response = self.client.post(
            self.experiments_url(), {"run_id": str(run.id)}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        experiment, _ = self.register(run)
        self.assertEqual(
            self.client.get(self.experiments_url()).status_code, status.HTTP_200_OK
        )
        verify_url = f"{self.experiments_url()}{experiment.id}/verify/"
        self.assertEqual(
            self.client.post(verify_url).status_code, status.HTTP_403_FORBIDDEN
        )
        self.assertEqual(Experiment.objects.count(), 1)

    def test_non_member_gets_404(self):
        experiment, _ = self.register(self.make_run())
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(
            self.client.get(self.experiments_url()).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(
                f"{self.experiments_url()}{experiment.id}/"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                f"{self.experiments_url()}{experiment.id}/verify/"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_register_rejects_bad_runs_and_payloads(self):
        self.client.force_authenticate(user=self.owner)
        missing = self.client.post(self.experiments_url(), {}, format="json")
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)

        unknown = self.client.post(
            self.experiments_url(), {"run_id": str(uuid.uuid4())}, format="json"
        )
        self.assertEqual(unknown.status_code, status.HTTP_404_NOT_FOUND)

        pending = self.make_run(complete=False)
        not_completed = self.client.post(
            self.experiments_url(), {"run_id": str(pending.id)}, format="json"
        )
        self.assertEqual(not_completed.status_code, status.HTTP_400_BAD_REQUEST)

        stranger = User.objects.create_user(email="stranger@example.com")
        other_workspace = create_workspace(name="Other", owner=stranger)
        foreign_strategy = create_strategy(
            workspace=other_workspace, name="Foreign", created_by=stranger
        )
        foreign_version = add_strategy_version(
            strategy=foreign_strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={},
            created_by=stranger,
        )
        foreign_run = create_backtest_run(
            workspace=other_workspace,
            strategy_version=foreign_version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            created_by=stranger,
        )
        response = self.client.post(
            self.experiments_url(), {"run_id": str(foreign_run.id)}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Experiment.objects.count(), 0)