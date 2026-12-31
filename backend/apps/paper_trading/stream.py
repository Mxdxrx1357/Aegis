"""Server-sent events for live paper account equity and intraday P&L."""

import time

from apps.sse import snapshot_events

from .models import PaperAccount
from .services import account_intraday_pnl


def paper_account_topic(account_id) -> str:
    return f"paper:account:{account_id}"


def _snapshot_payload(account: PaperAccount) -> dict:
    from .views import _account_detail_payload

    payload = _account_detail_payload(account)
    payload["intraday"] = account_intraday_pnl(account)
    return payload


def paper_account_stream_events(
    account: PaperAccount,
    *,
    max_events: int = 0,
    poll_interval: float = 2.0,
    heartbeat_every: float = 15.0,
    sleep=time.sleep,
    clock=time.monotonic,
):
    """Yield SSE text chunks for one paper account.

    The account is read again for every snapshot. The view loaded its copy
    when the stream opened, while other requests (kill switch, orders, fills)
    change the account in the database for as long as the stream stays open.
    """
    account_id = account.pk

    def snapshot() -> dict:
        fresh = PaperAccount.objects.select_related("workspace").get(pk=account_id)
        return _snapshot_payload(fresh)

    return snapshot_events(
        paper_account_topic(account_id),
        snapshot,
        max_events=max_events,
        poll_interval=poll_interval,
        heartbeat_every=heartbeat_every,
        sleep=sleep,
        clock=clock,
    )
