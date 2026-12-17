"""Celery tasks for paper trading."""

from celery import shared_task

from .models import PaperAccount
from .services import process_pending_orders


@shared_task
def process_paper_pending_orders() -> int:
    """Fill or reject pending limit orders for every active paper account."""
    changed = 0
    for account in PaperAccount.objects.filter(is_active=True):
        changed += process_pending_orders(account=account)
    return changed
