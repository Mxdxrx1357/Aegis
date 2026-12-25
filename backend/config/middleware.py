"""Small request-scoped middleware.

``RequestIdMiddleware`` assigns every request a stable request id. Clients can
pass ``X-Request-ID`` to correlate a request with their own logs; otherwise a
new UUID is generated. The id is stored on ``request.request_id`` and echoed
back in the ``X-Request-ID`` response header so support and logs can be
matched.
"""

import re
import uuid

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
RESPONSE_HEADER = "X-Request-ID"


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = (request.META.get("HTTP_X_REQUEST_ID") or "").strip()
        request_id = supplied if REQUEST_ID_PATTERN.fullmatch(supplied) else uuid.uuid4().hex
        request.request_id = request_id
        response = self.get_response(request)
        response[RESPONSE_HEADER] = request_id
        return response