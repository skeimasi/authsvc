"""Centralised API error format.

Every error response looks like::

    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}
"""

import logging

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .logging import get_request_id

logger = logging.getLogger(__name__)


def error_payload(code: str, message: str, details=None) -> dict:
    payload = {"code": code, "message": message, "request_id": get_request_id()}
    if details:
        payload["details"] = details
    return {"error": payload}


def api_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)

    if response is None:
        # Unexpected error: log with traceback, return a generic body (no internals leaked).
        logger.exception("Unhandled exception in API view")
        return Response(
            error_payload("server_error", "An unexpected error occurred."),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    data = response.data
    if isinstance(exc, ValidationError):
        response.data = error_payload("validation_error", "One or more fields are invalid.", data)
    else:
        detail = data.get("detail") if isinstance(data, dict) else data
        code = getattr(detail, "code", None) or "error"
        details = None
        wait = getattr(exc, "wait", None)
        if wait is not None:
            details = {"retry_after": int(wait)}
        response.data = error_payload(code, str(detail), details)
    return response
