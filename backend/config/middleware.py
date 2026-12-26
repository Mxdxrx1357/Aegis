"""Small request-scoped middleware.

``RequestIdMiddleware`` assigns every request a stable request id. Clients can
pass ``X-Request-ID`` to correlate a request with their own logs; otherwise a
new UUID is generated. The id is stored on ``request.request_id`` and echoed
back in the ``X-Request-ID`` response header so support and logs can be
matched.
"""

import contextvars
import re
import uuid

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
RESPONSE_HEADER = "X-Request-ID"

request_id_var = contextvars.ContextVar("request_id", default="")


def get_request_id() -> str:
    return request_id_var.get()


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = (request.META.get("HTTP_X_REQUEST_ID") or "").strip()
        request_id = supplied if REQUEST_ID_PATTERN.fullmatch(supplied) else uuid.uuid4().hex
        request.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            response = self.get_response(request)
        except Exception:
            request_id_var.reset(token)
            raise
        response[RESPONSE_HEADER] = request_id
        request_id_var.reset(token)
        return response


class RequestIdLogFilter:
    """Inject the current request id into log records."""

    def filter(self, record):
        record.request_id = get_request_id()
        return True