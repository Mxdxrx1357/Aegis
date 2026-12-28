# 0070 - Web process resource gauges

## Status

Accepted (M7 - Phase 10 analytics and observability).

## Context

Phase 10 lists system resource monitoring. Container-level CPU and memory
belong to the host or the container runtime (Docker stats, cAdvisor, the
orchestrator), but ``/metrics/`` said nothing about the resources the Django
web process itself uses. A leak, a runaway thread count or a worker that
keeps burning CPU was only visible in ``docker stats``, not in the same
Prometheus series as the rest of the application metrics.

The project does not depend on ``psutil`` and should not add a dependency
only for three numbers that the standard library and a small platform call can
provide.

## Decision

`/metrics/` gains a ``_process_gauges()`` section that reports the
resources of the process answering the scrape:

1. **``aegis_process_cpu_seconds_total``** is user plus system CPU seconds
   from ``os.times()``. It is exposed as a counter and never decreases within
   a process; Prometheus ``rate()`` gives CPU usage per second.
2. **``aegis_process_threads``** is ``threading.active_count()``, the live
   Python threads in the process.
3. **``aegis_process_resident_memory_bytes``** is the current working set:
   - Linux reads ``/proc/self/statm``;
   - Windows calls ``GetProcessMemoryInfo`` through ``ctypes`` for the
     working set size;
   - other POSIX systems fall back to ``getrusage(RUSAGE_SELF).ru_maxrss``
     (the peak RSS, which is the only counter easily available there).

If no memory counter is available the memory metric is omitted instead of
reporting a fake zero. A failure in the time call reports zero CPU seconds
rather than breaking the scrape; the rest of the metrics keep rendering.

## Consequences

- Each web worker process reports its own CPU, memory and thread count. With
  several Gunicorn or Uvicorn workers, Prometheus sees one series per
  instance and can aggregate with ``sum()`` or ``max()``; a single-worker
  deployment sees the process totals directly.
- Celery workers, Beat and the runner service are separate processes and are
  not included. They already report liveness through heartbeats and the
  scheduled job ledger; per-worker resource metrics would need a metrics
  endpoint or exporter in those processes and are a separate follow-up.
- Host-wide CPU, disk and network utilisation stay the responsibility of the
  container runtime or node exporter.
