from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .phone import normalize_phone_number


class PhoneNumberField(serializers.CharField):
    """Accepts common phone number notations and returns the E.164 form."""

    default_error_messages = {"invalid": "Enter a valid phone number in international format (e.g. +31612345678)."}

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 32)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        try:
            return normalize_phone_number(value)
        except DjangoValidationError:
            self.fail("invalid")
