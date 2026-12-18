import logging
import re
import time
import uuid

from .logging import request_id_var

logger = logging.getLogger("apps.request")
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class RequestIDMiddleware:
    """Assigns a request id (honouring a sane inbound X-Request-ID), logs one line per request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        inbound = request.META.get("HTTP_X_REQUEST_ID", "")
        request_id = inbound if _VALID_REQUEST_ID.match(inbound) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        request.request_id = request_id
        started = time.monotonic()
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            self._log(request, response, started, request_id)
        finally:
            request_id_var.reset(token)
        return response

    @staticmethod
    def _log(request, response, started: float, request_id: str) -> None:
        duration_ms = round((time.monotonic() - started) * 1000, 1)
        user = getattr(request, "user", None)
        # Path only (no query string), user id only (no personal data).
        level = logging.DEBUG if request.path.startswith("/health/") else logging.INFO
        logger.log(
            level,
            "%s %s -> %s (%sms)",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
            extra={
                "http_method": request.method,
                "http_path": request.path,
                "http_status": response.status_code,
                "duration_ms": duration_ms,
                "user_id": str(user.pk) if getattr(user, "is_authenticated", False) else None,
            },
        )
