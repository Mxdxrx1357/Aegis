"""Entry point for the packaged desktop backend."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# When frozen by PyInstaller, serve the bundled frontend and use a writable db.
if getattr(sys, "frozen", False):
    bundle = Path(sys._MEIPASS)
    ROOT = bundle
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    frontend_dir = bundle / "frontend_out"
    if frontend_dir.is_dir():
        os.environ.setdefault("AEGIS_FRONTEND_DIR", str(frontend_dir))
    data_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aegis"
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("AEGIS_DB_PATH", str(data_dir / "aegis.sqlite3"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_DEBUG", "true")
if "DJANGO_ALLOWED_HOSTS" not in os.environ:
    os.environ["DJANGO_ALLOWED_HOSTS"] = "127.0.0.1,localhost"

import django

django.setup()

from django.core.management import call_command, execute_from_command_line

call_command("migrate", run_syncdb=True, verbosity=0)

execute_from_command_line(
    ["manage.py", "runserver", "127.0.0.1:8000", "--noreload"]
)