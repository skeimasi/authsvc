"""Phone number normalisation. The canonical form is E.164 (e.g. +31612345678)."""

import re

import phonenumbers
from django.conf import settings
from django.core.exceptions import ValidationError

E164_REGEX = r"^\+[1-9][0-9]{6,14}$"
_E164 = re.compile(E164_REGEX)


def normalize_phone_number(raw: str) -> str:
    """Return the E.164 form of `raw` or raise django ValidationError."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("Enter a valid phone number.", code="invalid_phone")
    try:
        parsed = phonenumbers.parse(raw.strip(), getattr(settings, "DEFAULT_PHONE_REGION", None))
    except phonenumbers.NumberParseException:
        raise ValidationError(
            "Enter a valid phone number in international format (e.g. +31612345678).", code="invalid_phone"
        ) from None
    if not phonenumbers.is_valid_number(parsed):
        raise ValidationError(
            "Enter a valid phone number in international format (e.g. +31612345678).", code="invalid_phone"
        )
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def validate_e164(value: str) -> None:
    if not _E164.match(value or ""):
        raise ValidationError("Phone number must be in E.164 format (e.g. +31612345678).", code="invalid_phone")
