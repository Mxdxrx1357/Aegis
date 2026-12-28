"""Celery tasks for broker connections and automatic strategy links."""

from datetime import timezone as dt_timezone

from celery import shared_task
from django.utils.dateparse import parse_datetime

from apps.markets.models import Instrument
from apps.workspaces.jobs import scheduled_job

from .broker_ops import (
    monitor_broker_connections,
    reconcile_broker_connections,
    sync_broker_connections,
)
from .services import catch_up_broker_strategy_links, process_broker_strategy_links


@shared_task
@scheduled_job
def catch_up_broker_strategy_links_task() -> int:
    return catch_up_broker_strategy_links()


@shared_task
@scheduled_job
def monitor_broker_connections_task() -> dict:
    return monitor_broker_connections()


@shared_task
@scheduled_job
def evaluate_broker_credential_rotation_task() -> int:
    from .broker_ops import evaluate_broker_credential_rotation

    return evaluate_broker_credential_rotation()


@shared_task
@scheduled_job
def reconcile_broker_connections_task() -> dict:
    return reconcile_broker_connections()


@shared_task
@scheduled_job
def sync_broker_orders_task() -> dict:
    return sync_broker_connections()


@shared_task
def run_broker_strategy_links(instrument_id, timeframe: str, timestamps) -> int:
    instrument = Instrument.objects.filter(pk=instrument_id).first()
    if instrument is None:
        return 0
    parsed = []
    for raw in timestamps:
        value = parse_datetime(raw) if isinstance(raw, str) else raw
        if value is None:
            continue
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt_timezone.utc)
        parsed.append(value)
    return process_broker_strategy_links(
        instrument=instrument, timeframe=timeframe, timestamps=parsed
    )
