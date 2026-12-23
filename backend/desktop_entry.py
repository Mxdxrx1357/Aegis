"""Entry point for the packaged desktop backend."""

import os
import sys
from pathlib import Path


def configure():
    """Set paths and defaults for the bundled desktop runtime."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if getattr(sys, "frozen", False):
        frontend = root / "frontend_out"
        if frontend.is_dir():
            os.environ.setdefault("AEGIS_FRONTEND_DIR", str(frontend))
        data_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aegis"
        data_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("AEGIS_DB_PATH", str(data_dir / "aegis.sqlite3"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.environ.setdefault("DJANGO_DEBUG", "true")
    os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
    os.environ.setdefault("AEGIS_CELERY_TASK_ALWAYS_EAGER", "true")


def main():
    configure()
    import django

    django.setup()
    from django.core.management import call_command

    call_command("migrate", run_syncdb=True, verbosity=0)

    from waitress import serve

    from config.wsgi import application
    from desktop_scheduler import DesktopScheduler

    port = int(os.environ.get("AEGIS_PORT", "8000"))
    scheduler = DesktopScheduler()
    scheduler.start()
    try:
        serve(application, host="127.0.0.1", port=port)
    finally:
        scheduler.stop()


if __name__ == "__main__":
    main()
