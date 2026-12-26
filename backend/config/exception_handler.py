from rest_framework.views import exception_handler as drf_exception_handler

from config.middleware import get_request_id


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is not None:
        request = context.get("request")
        request_id = getattr(request, "request_id", None) or get_request_id()
        if isinstance(response.data, dict):
            response.data.setdefault("request_id", request_id)
        response["X-Request-ID"] = request_id
    return response