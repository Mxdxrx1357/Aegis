"""Entry point for the packaged desktop backend."""

import os
import runpy
import sys
from pathlib import Path

SANDBOX_HARNESS_FLAG = "--aegis-sandbox-harness"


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
        # The desktop app has no Docker. Run strategy code in a child process
        # unless the user sets SANDBOX_RUNNER_URL to an external runner.
        os.environ.setdefault("AEGIS_SANDBOX_LOCAL", "true")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.environ.setdefault("DJANGO_DEBUG", "true")
    os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
    os.environ.setdefault("AEGIS_CELERY_TASK_ALWAYS_EAGER", "true")


def run_sandbox_harness() -> None:
    """Run the strategy harness in this child process and exit."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    harness = root / "harness.py"
    if not harness.is_file():
        harness = (
            Path(__file__).resolve().parents[1]
            / "infrastructure"
            / "docker"
            / "sandbox"
            / "harness.py"
        )
    if not harness.is_file():
        print("The strategy harness is not available.", file=sys.stderr)
        raise SystemExit(1)
    runpy.run_path(str(harness), run_name="__main__")


import sqlite3

BACKUP_FLAG = "--aegis-backup"
RESTORE_FLAG = "--aegis-restore"
DIAGNOSTICS_FLAG = "--aegis-diagnostics"


def verify_database() -> None:
    """Fail early when the local SQLite database is corrupt."""
    db_path = os.environ.get("AEGIS_DB_PATH")
    if not db_path or not os.path.exists(db_path):
        return
    try:
        connection = sqlite3.connect(db_path)
        result = connection.execute("PRAGMA integrity_check").fetchone()
        connection.close()
    except Exception as exc:  # pragma: no cover - defensive
        raise RuntimeError(f"Could not open the database: {exc}") from exc
    if not result or result[0] != "ok":
        raise RuntimeError(
            f"The local database failed its integrity check: {result[0] if result else 'unknown'}"
        )


def main():
    if SANDBOX_HARNESS_FLAG in sys.argv[1:]:
        run_sandbox_harness()
        return
    if BACKUP_FLAG in sys.argv[1:]:
        from desktop_backup import backup_database

        configure()
        index = sys.argv.index(BACKUP_FLAG)
        backup_database(sys.argv[index + 1])
        print(f"Backed up database to {sys.argv[index + 1]}")
        return
    if RESTORE_FLAG in sys.argv[1:]:
        from desktop_backup import restore_database

        configure()
        index = sys.argv.index(RESTORE_FLAG)
        restore_database(sys.argv[index + 1])
        print("Restored database.")
        return
    if DIAGNOSTICS_FLAG in sys.argv[1:]:
        from desktop_diagnostics import export_diagnostics

        configure()
        index = sys.argv.index(DIAGNOSTICS_FLAG)
        export_diagnostics(sys.argv[index + 1], log_dir=os.environ.get("AEGIS_LOG_DIR"))
        print(f"Diagnostics written to {sys.argv[index + 1]}")
        return
    configure()
    verify_database()
    import django

    django.setup()
    from django.core.management import call_command

    call_command("migrate", run_syncdb=True, verbosity=0)

    from waitress import serve

    from config.wsgi import application
    from desktop_scheduler import DesktopScheduler

    port = int(os.environ.get("AEGIS_PORT", "8000"))
    safe_mode = os.environ.get("AEGIS_SAFE_MODE", "").lower() in ("1", "true", "yes")
    scheduler = None
    if not safe_mode:
        scheduler = DesktopScheduler()
        scheduler.start()
    try:
        serve(application, host="127.0.0.1", port=port)
    finally:
        if scheduler is not None:
            scheduler.stop()


if __name__ == "__main__":
    main()
