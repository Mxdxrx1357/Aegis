"""Celery tasks for backtesting."""

import logging

from celery import shared_task

from apps.strategies.runner import StrategyRunner
from apps.strategies.runner_service import configured_runner

from .batches import execute_backtest_batch, execute_portfolio_backtest
from .models import BacktestBatch, BacktestRun, PortfolioBacktest
from .services import (
    QUEUE_FAILURE_MESSAGE,
    execute_backtest_run,
    fail_backtest_run,
)

logger = logging.getLogger(__name__)


def prune_old_backtest_runs(*, retention_days=None, now=None, dry_run=False) -> int:
    """Delete unpinned old backtest runs according to BACKTEST_RUN_RETENTION_DAYS."""
    from .retention import prune_old_backtest_runs as prune

    return prune(retention_days=retention_days, now=now, dry_run=dry_run)


def prune_old_experiments(*, retention_days=None, now=None, dry_run=False) -> int:
    """Delete old experiments according to EXPERIMENT_RETENTION_DAYS."""
    from .retention import prune_old_experiments as prune

    return prune(retention_days=retention_days, now=now, dry_run=dry_run)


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


@shared_task
def run_backtest_batch_task(batch_id: str) -> str:
    """Execute every run in a sweep or walk-forward batch."""
    batch = execute_backtest_batch(batch_id, runner=get_runner())
    return batch.status if batch is not None else "missing"


@shared_task
def run_portfolio_backtest_task(portfolio_id: str) -> str:
    """Execute every leg of a portfolio backtest."""
    portfolio = execute_portfolio_backtest(portfolio_id, runner=get_runner())
    return portfolio.status if portfolio is not None else "missing"


def enqueue_batch(batch: BacktestBatch) -> None:
    """Send a batch to Celery. Mark it failed if the queue is down."""
    try:
        run_backtest_batch_task.delay(str(batch.id))
    except Exception as exc:
        logger.exception("Could not queue backtest batch %s", batch.id)
        BacktestBatch.objects.filter(pk=batch.pk).update(
            status=BacktestBatch.Status.FAILED,
            error_message=QUEUE_FAILURE_MESSAGE,
        )
        raise BacktestQueueError(QUEUE_FAILURE_MESSAGE) from exc


def enqueue_portfolio(portfolio: PortfolioBacktest) -> None:
    """Send a portfolio backtest to Celery. Mark it failed if the queue is down."""
    try:
        run_portfolio_backtest_task.delay(str(portfolio.id))
    except Exception as exc:
        logger.exception("Could not queue portfolio backtest %s", portfolio.id)
        PortfolioBacktest.objects.filter(pk=portfolio.pk).update(
            status=PortfolioBacktest.Status.FAILED,
            error_message=QUEUE_FAILURE_MESSAGE,
        )
        raise BacktestQueueError(QUEUE_FAILURE_MESSAGE) from exc
