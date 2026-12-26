import tempfile
import zipfile
from pathlib import Path

from django.test import TestCase

from desktop_diagnostics import export_diagnostics


class DesktopDiagnosticsTests(TestCase):
    def test_export_writes_redacted_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            log_dir.mkdir()
            (log_dir / "app.log").write_text("ok\nAEGIS_SECRET_TOKEN=abc123\n", encoding="utf-8")
            target = Path(tmp) / "diagnostics.zip"
            export_diagnostics(target, log_dir=log_dir)
            self.assertTrue(target.is_file())
            with zipfile.ZipFile(target) as archive:
                names = archive.namelist()
                self.assertIn("info.txt", names)
                self.assertIn("logs/app.log", names)
                info = archive.read("info.txt").decode()
                self.assertIn("Python:", info)
                log = archive.read("logs/app.log").decode()
                self.assertNotIn("abc123", log)
                self.assertIn("<redacted>", log)
