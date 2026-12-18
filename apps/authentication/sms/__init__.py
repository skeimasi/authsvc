from django.conf import settings
from django.utils.module_loading import import_string

from .base import SMSBackend, SMSDeliveryError

__all__ = ["SMSBackend", "SMSDeliveryError", "get_sms_backend"]


def get_sms_backend() -> SMSBackend:
    return import_string(settings.SMS_BACKEND)()
