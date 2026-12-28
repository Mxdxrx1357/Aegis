"""Shared helper for tests that exercise async wrappers touching the database."""

import asyncio

from asgiref.sync import sync_to_async
from django.db import connections


class CloseAsyncWorkerConnectionsMixin:
    """Close the database connection held by asgiref's shared worker thread.

    ``sync_to_async`` (with the default ``thread_sensitive=True``) runs
    callbacks in a process-wide worker thread. Calling async wrappers such as
    ``handle_paper_kline_message`` or ``record_paper_stream_heartbeat_async``
    from a test therefore opens a database connection on that thread, which
    outlives the test and blocks PostgreSQL from dropping the test database
    during teardown. Running ``connections.close_all`` through the same
    executor closes it from the thread that owns it.
    """

    def tearDown(self):
        asyncio.run(sync_to_async(connections.close_all)())
        super().tearDown()
