import sys

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ..base import SMSBackend


class ConsoleSMSBackend(SMSBackend):
    """DEVELOPMENT ONLY: prints the message (including the OTP) to the server's stdout.

    Deliberately bypasses the logging system so codes can never end up in log files
    or log aggregation. Refuses to run unless DEBUG is on.
    """

    def __init__(self) -> None:
        if not settings.DEBUG:
            raise ImproperlyConfigured("ConsoleSMSBackend may only be used with DEBUG=True.")

    def send(self, phone_number: str, message: str) -> None:
        sys.stdout.write(f"\n[DEV SMS] to={phone_number}  {message}\n\n")
        sys.stdout.flush()
