#!/usr/bin/env python3
"""Run a long-duration soak check against a running Aegis server.

Example (15 minutes, one sample every 5 seconds):
  python scripts/soak.py --base-url http://127.0.0.1:8000 \
    --duration 900 --interval 5

The script polls /healthz/, /readyz/ and /metrics/ without signing in. It
counts failed checks, then compares the first and last /metrics/ samples of
aegis_process_resident_memory_bytes, aegis_process_threads and
aegis_process_cpu_seconds_total to report memory, thread and CPU drift. It
prints a summary and exits with status 1 when checks fail or when memory or
thread growth exceeds the configured limits.
"""

import argparse
import os
import time
import urllib.error
import urllib.request

MEMORY_METRIC = "aegis_process_resident_memory_bytes"
THREADS_METRIC = "aegis_process_threads"
CPU_METRIC = "aegis_process_cpu_seconds_total"


def fetch(url, timeout):
    """GET a URL and return (status, body). Status 0 means a network error."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, body
    except urllib.error.HTTPError as exc:
        try:
            exc.read()
        except Exception:  # noqa: BLE001 - the error body is not needed.
            pass
        return exc.code, ""
    except Exception as exc:  # noqa: BLE001 - report network failure as status 0.
        return 0, str(exc)


def parse_metrics(text):
    """Parse Prometheus text exposition into {metric_name: value}.

    Comment and blank lines are ignored. Label sets are stripped; several
    series with the same name are summed. Lines that cannot be parsed are
    skipped so one malformed metric does not hide the rest.
    """
    values = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "{" in line:
            name, _, remainder = line.partition("{")
            close = remainder.find("}")
            if close == -1:
                continue
            rest = remainder[close + 1 :].strip()
        else:
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            name, rest = parts
        name = name.strip()
        if not name or not rest:
            continue
        try:
            value = float(rest.split()[0])
        except ValueError:
            continue
        values[name] = values.get(name, 0.0) + value
    return values


def _probe(fetcher, url, timeout, path, failures):
    status, body = fetcher(url, timeout)
    if status == 200:
        return True, body
    detail = f"status={status}" if status else body
    failures.append(f"GET {path} -> {detail}")
    return False, ""


def take_sample(fetcher, base_url, timeout, elapsed=0.0):
    """Probe the three endpoints once and return a sample dict."""
    failures = []
    health_ok, _ = _probe(
        fetcher, f"{base_url}/healthz/", timeout, "/healthz/", failures
    )
    ready_ok, _ = _probe(
        fetcher, f"{base_url}/readyz/", timeout, "/readyz/", failures
    )
    metrics_ok, metrics_body = _probe(
        fetcher, f"{base_url}/metrics/", timeout, "/metrics/", failures
    )
    metrics = parse_metrics(metrics_body) if metrics_ok else {}
    return {
        "elapsed": round(elapsed, 3),
        "ok": not failures,
        "health_ok": health_ok,
        "ready_ok": ready_ok,
        "metrics_ok": metrics_ok,
        "failure": failures[0] if failures else None,
        "memory_bytes": metrics.get(MEMORY_METRIC),
        "threads": metrics.get(THREADS_METRIC),
        "cpu_seconds": metrics.get(CPU_METRIC),
    }


def collect_samples(
    base_url,
    duration,
    interval,
    timeout,
    fetcher=fetch,
    clock=time.monotonic,
    sleep=time.sleep,
):
    """Probe until duration seconds have passed and return the samples.

    One sample is taken at the start and one at the end, so a short run still
    has two points to compare. The clock and sleep functions are injectable
    for tests.
    """
    samples = []
    started = clock()
    deadline = started + duration
    while True:
        sample = take_sample(fetcher, base_url, timeout, elapsed=clock() - started)
        samples.append(sample)
        remaining = deadline - clock()
        if remaining <= 0:
            break
        sleep(min(interval, remaining))
    return samples


def summarize(
    samples, *, max_failures=0, max_memory_growth_bytes=None, max_thread_growth=None
):
    """Summarize samples and apply failure and drift thresholds.

    Growth is the last sample minus the first sample that carried the metric;
    a negative threshold disables that check. Memory peaks are reported but
    only the end-to-start drift is compared with the limit.
    """
    failures = [item for item in samples if not item.get("ok")]
    memory = [
        int(item["memory_bytes"])
        for item in samples
        if item.get("memory_bytes") is not None
    ]
    threads = [
        int(item["threads"]) for item in samples if item.get("threads") is not None
    ]
    cpu = [
        float(item["cpu_seconds"])
        for item in samples
        if item.get("cpu_seconds") is not None
    ]
    memory_growth = memory[-1] - memory[0] if memory else None
    threads_growth = threads[-1] - threads[0] if threads else None
    reasons = []
    if not samples:
        reasons.append("no samples collected")
    if len(failures) > max_failures:
        reasons.append(f"{len(failures)} failed check(s) (limit {max_failures})")
    if (
        max_memory_growth_bytes is not None
        and max_memory_growth_bytes >= 0
        and memory_growth is not None
        and memory_growth > max_memory_growth_bytes
    ):
        reasons.append(
            f"memory grew by {memory_growth} bytes (limit {max_memory_growth_bytes})"
        )
    if (
        max_thread_growth is not None
        and max_thread_growth >= 0
        and threads_growth is not None
        and threads_growth > max_thread_growth
    ):
        reasons.append(
            f"threads grew by {threads_growth} (limit {max_thread_growth})"
        )
    return {
        "samples": len(samples),
        "checks": len(samples) * 3,
        "failures": len(failures),
        "first_failure": failures[0].get("failure") if failures else None,
        "memory_start": memory[0] if memory else None,
        "memory_end": memory[-1] if memory else None,
        "memory_peak": max(memory) if memory else None,
        "memory_growth": memory_growth,
        "threads_start": threads[0] if threads else None,
        "threads_end": threads[-1] if threads else None,
        "threads_peak": max(threads) if threads else None,
        "threads_growth": threads_growth,
        "cpu_start": cpu[0] if cpu else None,
        "cpu_end": cpu[-1] if cpu else None,
        "cpu_delta": cpu[-1] - cpu[0] if cpu else None,
        "ok": not reasons,
        "reasons": reasons,
    }


def _fmt(value):
    return "unavailable" if value is None else str(value)


def format_summary(summary):
    """Return the summary as printable lines."""
    lines = [
        f"Samples: {summary['samples']}",
        f"Checks: {summary['checks']}",
        f"Failed checks: {summary['failures']}",
    ]
    if summary["first_failure"]:
        lines.append(f"First failure: {summary['first_failure']}")
    lines.extend(
        [
            f"Memory start bytes: {_fmt(summary['memory_start'])}",
            f"Memory end bytes: {_fmt(summary['memory_end'])}",
            f"Memory peak bytes: {_fmt(summary['memory_peak'])}",
            f"Memory growth bytes: {_fmt(summary['memory_growth'])}",
            f"Threads start: {_fmt(summary['threads_start'])}",
            f"Threads end: {_fmt(summary['threads_end'])}",
            f"Threads peak: {_fmt(summary['threads_peak'])}",
            f"Threads growth: {_fmt(summary['threads_growth'])}",
            f"CPU seconds start: {_fmt(summary['cpu_start'])}",
            f"CPU seconds end: {_fmt(summary['cpu_end'])}",
            f"CPU seconds delta: {_fmt(summary['cpu_delta'])}",
            f"Result: {'OK' if summary['ok'] else 'FAILED'}",
        ]
    )
    for reason in summary["reasons"]:
        lines.append(f"Reason: {reason}")
    return lines


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AEGIS_SMOKE_BASE_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=300.0,
        help="Total soak time in seconds (default: 300).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Seconds between samples (default: 5).",
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--max-failures",
        type=int,
        default=0,
        help="Failed checks tolerated before exit status 1 (default: 0).",
    )
    parser.add_argument(
        "--max-memory-growth-mb",
        type=float,
        default=32.0,
        help=(
            "Fail when resident memory grows more than this many MiB between "
            "the first and last sample; negative disables the check "
            "(default: 32)."
        ),
    )
    parser.add_argument(
        "--max-thread-growth",
        type=int,
        default=4,
        help=(
            "Fail when the live thread count grows more than this between the "
            "first and last sample; negative disables the check (default: 4)."
        ),
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.duration <= 0:
        raise SystemExit("--duration must be greater than zero.")
    if args.interval <= 0:
        raise SystemExit("--interval must be greater than zero.")
    if args.timeout <= 0:
        raise SystemExit("--timeout must be greater than zero.")
    if args.max_failures < 0:
        raise SystemExit("--max-failures must not be negative.")
    base_url = args.base_url.rstrip("/")
    samples = collect_samples(base_url, args.duration, args.interval, args.timeout)
    max_memory_growth_bytes = (
        int(args.max_memory_growth_mb * 1024 * 1024)
        if args.max_memory_growth_mb >= 0
        else None
    )
    max_thread_growth = (
        args.max_thread_growth if args.max_thread_growth >= 0 else None
    )
    summary = summarize(
        samples,
        max_failures=args.max_failures,
        max_memory_growth_bytes=max_memory_growth_bytes,
        max_thread_growth=max_thread_growth,
    )
    for line in format_summary(summary):
        print(line)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
