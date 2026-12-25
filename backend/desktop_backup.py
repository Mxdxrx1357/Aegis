"""Backup and restore the desktop SQLite database."""

import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BACKUP_PREFIX = "aegis-backup-"


def database_path() -> Path:
    raw = os.environ.get("AEGIS_DB_PATH")
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parent / "db.sqlite3"


def required_migrations() -> dict[str, str]:
    """Return the latest migration file for each app that has migrations."""
    base = Path(__file__).resolve().parent
    result: dict[str, str] = {}
    apps_dir = base / "apps"
    for app_dir in sorted(apps_dir.iterdir()):
        migrations_dir = app_dir / "migrations"
        if not migrations_dir.is_dir():
            continue
        files = sorted(
            path.name
            for path in migrations_dir.glob("[0-9]*.py")
            if path.name != "__init__.py"
        )
        if files:
            result[app_dir.name] = files[-1]
    return result


def _validate_sqlite(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Database file not found: {path}")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if not result or result[0] != "ok":
        raise ValueError(f"Database integrity check failed: {result[0] if result else 'unknown'}")


def backup_database(destination: str | Path) -> Path:
    """Copy the live database to ``destination`` using SQLite's backup API."""
    source_path = database_path()
    _validate_sqlite(source_path)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    target = sqlite3.connect(str(destination))
    try:
        source.backup(target)
        target.commit()
    finally:
        target.close()
        source.close()
    _validate_sqlite(destination)
    return destination


def restore_database(source: str | Path, destination: str | Path | None = None) -> Path:
    """Replace the desktop database with a validated backup."""
    source_path = Path(source)
    _validate_sqlite(source_path)
    target_path = Path(destination) if destination is not None else database_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        backup_name = target_path.with_name(
            f"{target_path.name}.pre-restore-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        )
        shutil.copy2(target_path, backup_name)
    shutil.copy2(source_path, target_path)
    _validate_sqlite(target_path)
    return target_path


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print("Usage: desktop_backup.py backup <destination> | restore <source>", file=sys.stderr)
        return 2
    command, value = argv[0], argv[1]
    if command == "backup":
        result = backup_database(value)
        print(f"Backed up database to {result}")
        return 0
    if command == "restore":
        result = restore_database(value)
        print(f"Restored database to {result}")
        return 0
    print(f"Unknown command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
