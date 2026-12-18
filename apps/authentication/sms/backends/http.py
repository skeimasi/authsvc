import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ..base import SMSBackend, SMSDeliveryError

logger = logging.getLogger(__name__)


class HTTPGatewaySMSBackend(SMSBackend):
    """Generic JSON-over-HTTPS gateway adapter.

    POSTs ``{"to": ..., "message": ..., "sender": ...}`` with a Bearer token. Most providers
    need a small dedicated subclass (different payload/auth); override `build_request` for that.
    Credentials come from SMS_HTTP_URL / SMS_HTTP_API_KEY / SMS_HTTP_SENDER (environment).
    """

    def __init__(self) -> None:
        if not settings.SMS_HTTP_URL or not settings.SMS_HTTP_API_KEY:
            raise ImproperlyConfigured("SMS_HTTP_URL and SMS_HTTP_API_KEY must be set for HTTPGatewaySMSBackend.")
        if not settings.SMS_HTTP_URL.startswith("https://"):
            raise ImproperlyConfigured("SMS_HTTP_URL must use https://.")

    def build_request(self, phone_number: str, message: str) -> urllib.request.Request:
        body = json.dumps(
            {"to": phone_number, "message": message, "sender": settings.SMS_HTTP_SENDER}
        ).encode()
        return urllib.request.Request(
            settings.SMS_HTTP_URL,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.SMS_HTTP_API_KEY}",
            },
        )

    def send(self, phone_number: str, message: str) -> None:
        request = self.build_request(phone_number, message)
        try:
            with urllib.request.urlopen(request, timeout=settings.SMS_TIMEOUT_SECONDS) as response:  # noqa: S310
                if not 200 <= response.status < 300:
                    raise SMSDeliveryError(f"gateway returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            raise SMSDeliveryError(f"gateway returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Message deliberately excludes the request (it contains the OTP).
            raise SMSDeliveryError(f"gateway unreachable: {type(exc).__name__}") from exc
