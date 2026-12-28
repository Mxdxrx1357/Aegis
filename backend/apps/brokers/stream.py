"""Server-sent events for live broker positions and orders.

The broker page opens one ``text/event-stream`` connection instead of polling.
The stream waits on the shared event notifier, so order sync and worker updates
wake it at once. The server sends a ``snapshot`` event when the account,
positions or orders change, plus a comment heartbeat to keep the connection
alive.
"""

import time

from apps.sse import snapshot_events

from .models import BrokerConnection, BrokerOrder
from .notifications import broker_topic
from .serializers import BrokerOrderSerializer
from .services import broker_account_snapshot


def _snapshot_payload(connection: BrokerConnection) -> dict:
    snapshot = broker_account_snapshot(connection)
    orders = BrokerOrder.objects.filter(connection=connection).order_by("-created_at", "-id")
    return {
        "snapshot": snapshot,
        "orders": BrokerOrderSerializer(orders, many=True).data,
    }


def broker_stream_events(
    connection: BrokerConnection,
    *,
    max_events: int = 0,
    poll_interval: float = 3.0,
    heartbeat_every: float = 15.0,
    sleep=time.sleep,
    clock=time.monotonic,
):
    """Yield SSE text chunks for one broker connection.

    ``max_events`` stops after that many snapshot events. Zero means run until
    the client disconnects.
    """
    return snapshot_events(
        broker_topic(connection.pk),
        lambda: _snapshot_payload(connection),
        max_events=max_events,
        poll_interval=poll_interval,
        heartbeat_every=heartbeat_every,
        sleep=sleep,
        clock=clock,
    )
