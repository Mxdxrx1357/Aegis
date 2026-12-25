"""Small request-scoped middleware.

``RequestIdMiddleware`` assigns every request a stable request id. Clients can
pass ``X-Request-ID`` to correlate a request with their own logs; otherwise a
new UUID is generated. The id is stored on ``request.request_id`` and echoed
back in the ``X-Request-ID`` response header so support and logs can be
matched.
"""

import uuid

from django.utils.deprecation import MiddlewareMixin

REQUEST_ID_HEADER = "HTTP_X_REQUEST_ID"
RESPONSE_HEADER = "X-Request-ID"
MAX_REQUEST_ID_LENGTH = 128


def _clean(value: str) -> str:
    value = (value or "").strip()
    if not value or len(value) > MAX_REQUEST_ID_LENGTH:
        return ""
    # Keep only printable, header-safe characters.
    if any(ord(char) < 32 or char in "\r\n" for char in value):
        return ""
    return value


class RequestIdMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request_id = _clean(request.META.get(REQUEST_ID_HEADER, ""))
        if not request_id:
            request_id = uuid.uuid4().hex
        request.request_id = request_id

    def process_response(self, request, response):
        request_id = getattr(request, "request_id", None)
        if request_id:
            response[RESPONSE_HEADER] = request_id
        return response