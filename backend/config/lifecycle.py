"""Graceful shutdown helpers for long-running Aegis processes.

Docker and other orchestrators stop containers with SIGTERM and send SIGKILL
after a grace period. These helpers turn SIGTERM/SIGINT into an orderly stop:
async tasks are cancelled so their `finally` blocks close sockets, and
blocking HTTP servers can stop accepting connections while in-flight requests
finish.
"""

import asyncio
import contextlib
import signal
import threading

STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)


async def run_until_stopped(coro, *, signals=STOP_SIGNALS, loop=None):
    """Run ``coro`` until it finishes or the process gets a stop signal.

    On SIGINT or SIGTERM the task is cancelled and awaited, so cleanup in
    ``finally`` blocks runs before this returns. Returns the coroutine's result,
    or None when stopped by a signal. The previous signal handlers are restored
    afterwards. Cancellation from anywhere else is re-raised.
    """
    loop = loop or asyncio.get_running_loop()
    task = asyncio.ensure_future(coro)
    stopped = False
    installed = []

    def request_stop(*_args):
        nonlocal stopped
        if stopped:
            return
        stopped = True
        loop.call_soon_threadsafe(task.cancel)

    for sig in signals:
        try:
            previous = signal.getsignal(sig)
            loop.add_signal_handler(sig, request_stop)
        except (NotImplementedError, RuntimeError, ValueError):
            # Windows event loops and non-main threads cannot use
            # add_signal_handler; fall back to signal.signal where allowed.
            try:
                previous = signal.signal(sig, request_stop)
            except (ValueError, OSError):
                continue
            installed.append((sig, previous, False))
        else:
            installed.append((sig, previous, True))

    try:
        return await task
    except asyncio.CancelledError:
        if stopped:
            return None
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        raise
    finally:
        for sig, previous, via_loop in installed:
            if via_loop:
                with contextlib.suppress(Exception):
                    loop.remove_signal_handler(sig)
            if previous is not None:
                with contextlib.suppress(Exception):
                    signal.signal(sig, previous)


def install_stop_handlers(stop, *, signals=STOP_SIGNALS):
    """Run ``stop`` in a short-lived thread when a stop signal arrives.

    The thread keeps the signal handler free to return, so ``stop`` may block
    waiting for the main thread (for example ``HTTPServer.shutdown``).
    Returns the previous handlers for :func:`restore_stop_handlers`. Outside
    the main thread signal handlers cannot be installed and nothing changes.
    """

    def handle_stop(signum, frame):  # noqa: ARG001 - signal handler signature
        threading.Thread(target=stop, name="aegis-shutdown", daemon=True).start()

    previous_handlers = {}
    for sig in signals:
        try:
            previous_handlers[sig] = signal.signal(sig, handle_stop)
        except (ValueError, OSError):
            continue
    return previous_handlers


def restore_stop_handlers(previous_handlers):
    """Restore handlers returned by :func:`install_stop_handlers`."""
    for sig, previous in previous_handlers.items():
        if previous is not None:
            with contextlib.suppress(Exception):
                signal.signal(sig, previous)
