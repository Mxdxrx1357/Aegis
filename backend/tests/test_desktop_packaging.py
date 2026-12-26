import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

import desktop_entry
from config.views import serve_frontend
from desktop_scheduler import DesktopScheduler


class ServeFrontendTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "dist"
        (self.root / "_next").mkdir(parents=True)
        (self.root / "index.html").write_text("spa", encoding="utf-8")
        (self.root / "_next" / "app.js").write_text("js", encoding="utf-8")
        (base / "secret.txt").write_text("secret", encoding="utf-8")
        self.factory = RequestFactory()

    def get(self, path):
        with override_settings(FRONTEND_DIR=str(self.root)):
            return serve_frontend(self.factory.get("/"), path=path)

    def test_serves_index_for_root_and_spa_routes(self):
        for path in ("", "paper", "backtests/123"):
            response = self.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b"spa")
            response.close()

    def test_serves_existing_asset(self):
        response = self.get("_next/app.js")
        self.assertEqual(b"".join(response.streaming_content), b"js")
        response.close()

    def test_rejects_path_outside_frontend_dir(self):
        with self.assertRaises(Http404):
            self.get("../secret.txt")

    def test_rejects_when_index_is_missing(self):
        with tempfile.TemporaryDirectory() as empty:
            with override_settings(FRONTEND_DIR=empty):
                with self.assertRaises(Http404):
                    serve_frontend(self.factory.get("/"), path="")


class DesktopEntryTests(SimpleTestCase):
    def test_frozen_configure_sets_frontend_and_db_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "bundle"
            (bundle / "frontend_out").mkdir(parents=True)
            local = Path(tmp) / "local"
            env = {"LOCALAPPDATA": str(local)}
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                sys, "frozen", True, create=True
            ), mock.patch.object(sys, "_MEIPASS", str(bundle), create=True):
                for key in (
                    "AEGIS_FRONTEND_DIR",
                    "AEGIS_DB_PATH",
                    "DJANGO_SETTINGS_MODULE",
                    "DJANGO_DEBUG",
                    "DJANGO_ALLOWED_HOSTS",
                    "AEGIS_CELERY_TASK_ALWAYS_EAGER",
                ):
                    os.environ.pop(key, None)
                with mock.patch.object(sys, "path", list(sys.path)):
                    desktop_entry.configure()
                self.assertEqual(
                    os.environ["AEGIS_FRONTEND_DIR"], str(bundle / "frontend_out")
                )
                self.assertEqual(
                    os.environ["AEGIS_DB_PATH"], str(local / "Aegis" / "aegis.sqlite3")
                )
                self.assertTrue((local / "Aegis").is_dir())
                self.assertEqual(os.environ["DJANGO_DEBUG"], "true")
                self.assertEqual(
                    os.environ["DJANGO_ALLOWED_HOSTS"], "127.0.0.1,localhost"
                )
                self.assertEqual(
                    os.environ["AEGIS_CELERY_TASK_ALWAYS_EAGER"], "true"
                )


class DesktopSchedulerTests(SimpleTestCase):
    def test_due_tasks_follow_schedule_and_survive_failures(self):
        now = [100.0]
        calls = []

        def runner(path):
            calls.append(path)
            if path == "bad.task":
                raise RuntimeError("boom")

        schedule = {
            "fast": {"task": "good.task", "schedule": 60.0},
            "slow": {"task": "bad.task", "schedule": 120.0},
        }
        scheduler = DesktopScheduler(
            schedule=schedule, clock=lambda: now[0], runner=runner
        )
        outcomes = scheduler.run_due()
        self.assertEqual(calls, ["good.task", "bad.task"])
        self.assertTrue(outcomes[0]["ok"])
        self.assertFalse(outcomes[1]["ok"])
        self.assertEqual(outcomes[1]["error"], "boom")

        now[0] = 130.0
        self.assertEqual(scheduler.due(), [])
        now[0] = 160.0
        outcomes = scheduler.run_due()
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["task"], "fast")

    def test_start_and_stop_background_thread(self):
        scheduler = DesktopScheduler(
            schedule={"fast": {"task": "good.task", "schedule": 60.0}},
            runner=lambda path: None,
        )
        scheduler.start(poll_interval=0.05, initial_delay=100.0)
        self.assertTrue(scheduler.is_running)
        scheduler.stop(timeout=2.0)
        self.assertFalse(scheduler.is_running)


EXPECTED_DESKTOP_MIGRATIONS = {
    "accounts": "0004_alter_usersession_revoked_reason.py",
    "backtesting": "0009_backtestrun_data_hash_backtestrun_engine_version.py",
    "brokers": "0008_alter_brokerconnection_provider.py",
    "mailer": "0001_initial.py",
    "markets": "0004_remove_marketqualityincident_market_quality_unique_open_incident_and_more.py",
    "paper_trading": "0010_paperorder_client_order_id_and_more.py",
    "reporting": "0001_initial.py",
    "strategies": "0004_strategyversionapproval.py",
    "workspaces": "0026_remove_alert_alert_valid_kind_alert_alert_valid_kind.py",
}


class DesktopMigrationDriftTests(SimpleTestCase):
    def test_required_migration_list_matches_migration_folders(self):
        from desktop_backup import required_migrations

        actual = required_migrations()
        self.assertEqual(
            actual,
            EXPECTED_DESKTOP_MIGRATIONS,
            "Desktop required migration list drifted. Update "
            "EXPECTED_DESKTOP_MIGRATIONS and desktop_backup.required_migrations "
            "together when a migration is added.",
        )
