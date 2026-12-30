"""Tests for Celery queue routing and per-queue workers in production Compose."""

from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from config.celery import app

REPO_ROOT = Path(__file__).resolve().parents[2]


def routed_queue(task_name: str) -> str:
    return app.amqp.router.route({}, task_name)["queue"].name


class TaskRoutingTests(SimpleTestCase):
    def test_default_queues_are_declared(self):
        self.assertEqual(settings.CELERY_TASK_DEFAULT_QUEUE, "default")
        self.assertEqual(set(app.amqp.queues.keys()), {"default", "backtests", "maintenance"})

    def test_backtests_use_backtests_queue(self):
        for name in (
            "apps.backtesting.tasks.run_backtest_task",
            "apps.backtesting.tasks.run_backtest_batch_task",
            "apps.backtesting.tasks.run_portfolio_backtest_task",
        ):
            self.assertEqual(routed_queue(name), "backtests", name)

    def test_maintenance_tasks_use_maintenance_queue(self):
        expected = (
            "apps.markets.tasks.sync_binance_candles",
            "apps.markets.tasks.sync_equities_candles",
            "apps.markets.tasks.monitor_and_repair_market_data",
            "apps.markets.tasks.cross_check_market_data",
            "apps.markets.tasks.check_market_providers",
            "apps.reporting.tasks.send_scheduled_reports",
            "apps.paper_trading.tasks.evaluate_paper_drift",
            "apps.paper_trading.tasks.record_paper_equity_snapshots",
            "apps.workspaces.tasks.run_data_retention",
            "apps.workspaces.tasks.cleanup_old_audit_logs",
            "apps.workspaces.tasks.evaluate_secret_rotation_task",
            "apps.workspaces.tasks.backup_restore_drill_task",
            "apps.workspaces.tasks.maintain_scheduled_jobs",
            "apps.workspaces.tasks.send_api_token_expiry_reminders",
            "apps.brokers.tasks.reconcile_broker_connections_task",
            "apps.brokers.tasks.evaluate_broker_credential_rotation_task",
        )
        for name in expected:
            self.assertEqual(routed_queue(name), "maintenance", name)

    def test_trading_loop_tasks_stay_on_default_queue(self):
        for name in (
            "apps.paper_trading.tasks.process_paper_pending_orders",
            "apps.paper_trading.tasks.catch_up_paper_strategy_links",
            "apps.paper_trading.tasks.evaluate_paper_safety_pauses",
            "apps.paper_trading.tasks.reconcile_paper_accounts",
            "apps.paper_trading.tasks.evaluate_paper_risk_alerts",
            "apps.paper_trading.tasks.evaluate_paper_link_lag",
            "apps.paper_trading.tasks.evaluate_paper_execution_anomalies",
            "apps.paper_trading.tasks.run_paper_strategy_links",
            "apps.brokers.tasks.sync_broker_orders_task",
            "apps.brokers.tasks.monitor_broker_connections_task",
            "apps.brokers.tasks.catch_up_broker_strategy_links_task",
            "apps.brokers.tasks.run_broker_strategy_links",
            "apps.workspaces.tasks.process_alert_deliveries",
            "apps.workspaces.tasks.check_service_heartbeats",
            "apps.workspaces.tasks.record_celery_heartbeat",
            "apps.strategies.tasks.reap_stale_sandbox_runs",
            "apps.mailer.tasks.deliver_queued_emails_task",
        ):
            self.assertEqual(routed_queue(name), "default", name)

    def test_every_beat_task_is_routed_to_a_defined_queue(self):
        queue_names = set(app.amqp.queues.keys())
        for entry in settings.CELERY_BEAT_SCHEDULE.values():
            self.assertIn(routed_queue(entry["task"]), queue_names, entry["task"])


class ProductionComposeWorkerTests(SimpleTestCase):
    def test_each_queue_has_its_own_worker_service(self):
        import yaml

        compose = yaml.safe_load(
            (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
        )
        services = compose["services"]
        expected = {
            "worker": "-Q default",
            "worker-backtests": "-Q backtests",
            "worker-maintenance": "-Q maintenance",
        }
        for service_name, queue_flag in expected.items():
            command = services[service_name]["command"]
            self.assertIn("celery -A config worker", command)
            self.assertIn(queue_flag, command)
        self.assertIn("--concurrency=2", services["worker-maintenance"]["command"])
        self.assertIn("celery -A config beat", services["beat"]["command"])
