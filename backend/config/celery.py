"""Celery application for Project Aegis.

Read Celery settings from Django settings with the ``CELERY_`` prefix.
Tasks live in ``apps/<name>/tasks.py`` and are found by autodiscovery.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("aegis")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
