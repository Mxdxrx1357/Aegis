"""Run the real-time Binance kline stream for automatic paper trading.

Start it next to the Celery worker and Beat:

    python manage.py run_realtime_paper_stream

Each active paper strategy link on a Binance instrument adds its symbol and
timeframe to the stream. Closed candles are stored and the existing Celery
task runs the linked strategies as soon as the bar closes.
"""

import asyncio

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.markets.realtime import run_stream_supervisor
from apps.paper_trading.realtime import (
    discover_paper_kline_streams_async,
    handle_paper_kline_message,
    record_paper_stream_heartbeat_async,
)
from config.lifecycle import run_until_stopped


class Command(BaseCommand):
    help = "Stream Binance closed candles and trigger automatic paper strategy links."

    def handle(self, *args, **options):
        self.stdout.write("Starting real-time paper trading stream...")
        try:
            connections = asyncio.run(
                run_until_stopped(
                    run_stream_supervisor(
                        discover_streams=discover_paper_kline_streams_async,
                        on_message=handle_paper_kline_message,
                        base_url=settings.BINANCE_KLINE_STREAM_URL,
                        refresh_seconds=settings.REALTIME_STREAM_REFRESH_SECONDS,
                        discovery_seconds=settings.REALTIME_STREAM_DISCOVERY_SECONDS,
                        reconnect_seconds=settings.REALTIME_STREAM_RECONNECT_SECONDS,
                        on_heartbeat=record_paper_stream_heartbeat_async,
                        heartbeat_seconds=settings.REALTIME_STREAM_HEARTBEAT_SECONDS,
                    )
                )
            )
        except KeyboardInterrupt:
            connections = None
        if connections is None:
            self.stdout.write("Stopped real-time paper trading stream.")
