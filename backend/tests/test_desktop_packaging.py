import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, override_settings

import desktop_entry
from config.views import serve_frontend


class ServeFrontendTests(SimpleTestCase):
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
