"""Celery task tracing via signals."""

from celery import signals

from apps.observability.tracing import get_tracer


@signals.task_prerun.connect
def _task_prerun(task_id=None, task=None, **kwargs):
    tracer = get_tracer()
    try:
        task._aegis_span = tracer.start_as_current_span(
            f"celery.task.{getattr(task, 'name', 'unknown')}",
            attributes={"celery.task_id": str(task_id or "")},
        )
        task._aegis_span.__enter__()
    except Exception:  # noqa: BLE001
        task._aegis_span = None


@signals.task_postrun.connect
def _task_postrun(task_id=None, task=None, state=None, **kwargs):
    span = getattr(task, "_aegis_span", None)
    if span is None:
        return
    try:
        if state is not None:
            span.set_attribute("celery.state", str(state))
    except Exception:  # noqa: BLE001
        pass
    try:
        span.__exit__(None, None, None)
    except Exception:  # noqa: BLE001
        pass
    task._aegis_span = None