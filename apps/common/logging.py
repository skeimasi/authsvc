"""Logging helpers: request-id propagation and safe masking of personal data."""

import logging
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_var.get()


class RequestIDFilter(logging.Filter):
    """Adds `request_id` to every log record and strips the raw `request` object.

    Django attaches the request to its own 4xx/5xx records; its repr contains the full URL
    including the query string (which may hold phone numbers in staff searches), so it must
    never reach the log output.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        request = getattr(record, "request", None)
        request_id = request_id_var.get()
        if request_id == "-" and request is not None:
            # Django logs some responses outside our middleware (context already reset).
            request_id = getattr(request, "request_id", "-")
        if request_id == "-":
            # A previous handler's filter may already have resolved it (the record is shared).
            request_id = getattr(record, "request_id", "-")
        record.request_id = request_id
        if request is not None:
            del record.request
        return True


class BelowErrorFilter(logging.Filter):
    """Lets only records below ERROR through (ERROR+ goes to stderr)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < logging.ERROR


def mask_phone(phone_number: str) -> str:
    """'+31612345678' -> '+316*****78'. Never log full phone numbers."""
    if len(phone_number) <= 6:
        return "***"
    return f"{phone_number[:4]}{'*' * (len(phone_number) - 6)}{phone_number[-2:]}"
