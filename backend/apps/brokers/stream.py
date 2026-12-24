"""Server-sent events for live broker positions and orders.

The broker page opens one ``text/event-stream`` connection instead of polling.
The server sends a ``snapshot`` event when the account, positions or orders
change, plus a comment heartbeat to keep the connection alive.
"""

import json
import time

from django.core.exceptions import ValidationError

from .models import BrokerConnection, BrokerOrder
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
    last_payload = None
    last_sent_at = clock()
    sent = 0
    while True:
        try:
            payload = _snapshot_payload(connection)
            serialized = json.dumps(payload, default=str)
            if serialized != last_payload:
                last_payload = serialized
                yield f"event: snapshot\ndata: {serialized}\n\n"
                sent += 1
                last_sent_at = clock()
                if max_events and sent >= max_events:
                    return
            elif clock() - last_sent_at >= heartbeat_every:
                yield ": ping\n\n"
                last_sent_at = clock()
        except ValidationError as exc:
            detail = str(exc)
            yield f"event: error\ndata: {json.dumps({'detail': detail})}\n\n"
            if max_events and sent + 1 >= max_events:
                return
        sleep(poll_interval)
