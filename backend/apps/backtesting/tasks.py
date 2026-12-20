"""Celery tasks for backtesting."""

import logging

from celery import shared_task

from apps.strategies.runner import StrategyRunner
from apps.strategies.runner_service import configured_runner

from .models import BacktestRun
from .services import (
    QUEUE_FAILURE_MESSAGE,
    execute_backtest_run,
    fail_backtest_run,
)

logger = logging.getLogger(__name__)


class BacktestQueueError(RuntimeError):
    """The backtest could not be sent to the worker queue."""


def get_runner() -> StrategyRunner:
    """Return the runner for background backtests. Tests patch this function."""
    return configured_runner()


@shared_task
def run_backtest_task(run_id: str) -> str:
    """Run one pending backtest and return its stored status."""
    run = execute_backtest_run(run_id, runner=get_runner())
    return run.status if run is not None else "missing"


def enqueue_backtest(run: BacktestRun) -> None:
    """Send a pending run to Celery. Store a failed run if the queue is down."""
    try:
        run_backtest_task.delay(str(run.id))
    except Exception as exc:
        logger.exception("Could not queue backtest run %s", run.id)
        fail_backtest_run(run, QUEUE_FAILURE_MESSAGE)
        raise BacktestQueueError(QUEUE_FAILURE_MESSAGE) from exc
