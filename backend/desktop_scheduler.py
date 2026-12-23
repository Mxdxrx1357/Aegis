"""In-process scheduler for the packaged desktop app.

The web deployment uses Celery Beat and a worker. The desktop app ships
without Redis or a separate worker, so the same task schedule runs in a
background thread inside the desktop backend.
"""

import logging
import threading
import time

from django.conf import settings
from django.db import close_old_connections
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


def _run_task(path: str):
    close_old_connections()
    try:
        task = import_string(path)
        return task()
    finally:
        close_old_connections()


class DesktopScheduler:
    """Run Celery Beat tasks in a daemon thread inside the desktop backend."""

    def __init__(self, schedule=None, clock=time.monotonic, runner=None):
        source = settings.CELERY_BEAT_SCHEDULE if schedule is None else schedule
        self.schedule = dict(source)
        self.clock = clock
        self.runner = runner or _run_task
        self.next_run = {}
        self._stop_event = threading.Event()
        self._thread = None

    def due(self, now=None):
        now = self.clock() if now is None else now
        due = []
        for name, entry in self.schedule.items():
            due_at = self.next_run.get(name)
            if due_at is None or now >= due_at:
                due.append((name, entry["task"]))
        return due

    def run_due(self, now=None):
        now = self.clock() if now is None else now
        outcomes = []
        for name, path in self.due(now):
            interval = float(self.schedule[name].get("schedule", 60.0))
            self.next_run[name] = now + max(interval, 1.0)
            try:
                self.runner(path)
                outcomes.append({"task": name, "ok": True, "error": ""})
            except Exception as exc:  # noqa: BLE001 - keep the scheduler alive.
                logger.exception("Desktop scheduled task %s failed", name)
                outcomes.append({"task": name, "ok": False, "error": str(exc)[:200]})
        return outcomes

    def start(self, poll_interval: float = 5.0, initial_delay: float = 3.0):
        if self.is_running:
            return
        self._stop_event.clear()
        start_at = self.clock()
        for name, entry in self.schedule.items():
            interval = float(entry.get("schedule", 60.0))
            self.next_run[name] = start_at + min(interval, initial_delay)
        self._thread = threading.Thread(
            target=self._loop,
            args=(poll_interval,),
            name="aegis-desktop-scheduler",
            daemon=True,
        )
        self._thread.start()

    def _loop(self, poll_interval: float):
        while not self._stop_event.wait(poll_interval):
            self.run_due()

    def stop(self, timeout: float | None = None):
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
