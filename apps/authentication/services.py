"""OTP business logic. Framework-light: no request/response objects in here.

Security properties
-------------------
* Codes come from `secrets` (CSPRNG) and are stored only as a keyed hash
  (HMAC-SHA256 with SECRET_KEY, bound to challenge id + phone), so a database leak
  alone does not reveal codes or allow offline guessing.
* At most `OTP_MAX_VERIFY_ATTEMPTS` guesses per code; the code is burned afterwards.
* At most `OTP_MAX_REQUESTS_PER_HOUR` codes per phone number per hour and a resend
  cooldown, both enforced in the database (correct across workers and restarts).
* A per-phone PostgreSQL advisory lock serialises request/verify for one number,
  so concurrent requests cannot bypass cooldowns or attempt limits.
* Responses never distinguish unknown/known numbers or wrong/expired/burned codes.
"""

import logging
import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import Throttled

from apps.accounts.models import User
from apps.common.logging import mask_phone

from .exceptions import AccountDisabled, InvalidOTP, SMSUnavailable
from .models import OTPChallenge
from .sms import SMSDeliveryError, get_sms_backend

logger = logging.getLogger(__name__)

_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class OTPIssued:
    expires_in: int
    resend_in: int


def generate_code(length: int | None = None) -> str:
    length = length or settings.OTP_LENGTH
    return f"{secrets.randbelow(10**length):0{length}d}"


def hash_code(challenge_id: uuid.UUID, phone_number: str, code: str) -> str:
    return salted_hmac(
        "apps.authentication.otp", f"{challenge_id}:{phone_number}:{code}", algorithm="sha256"
    ).hexdigest()


def _lock_phone(phone_number: str) -> None:
    """Transaction-scoped advisory lock keyed by phone number (PostgreSQL)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"otp:{phone_number}"])


def _seconds(delta: timedelta) -> int:
    return max(1, math.ceil(delta.total_seconds()))


def request_otp(phone_number: str, ip: str | None = None) -> OTPIssued:
    now = timezone.now()
    cooldown = timedelta(seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)
    ttl = timedelta(seconds=settings.OTP_TTL_SECONDS)

    with transaction.atomic():
        _lock_phone(phone_number)
        recent = list(
            OTPChallenge.objects.filter(phone_number=phone_number, created_at__gte=now - _HOUR).order_by("-created_at")
        )
        if recent:
            wait = recent[0].created_at + cooldown - now
            if wait.total_seconds() > 0:
                raise Throttled(wait=_seconds(wait))
        if len(recent) >= settings.OTP_MAX_REQUESTS_PER_HOUR:
            # `recent` is newest-first: the Nth newest is the one that has to age out of the window.
            blocking = recent[settings.OTP_MAX_REQUESTS_PER_HOUR - 1]
            raise Throttled(wait=_seconds(blocking.created_at + _HOUR - now))

        # Only the newest code is ever valid.
        OTPChallenge.objects.filter(phone_number=phone_number, consumed_at__isnull=True).update(consumed_at=now)

        challenge_id = uuid.uuid4()
        code = generate_code()
        challenge = OTPChallenge.objects.create(
            id=challenge_id,
            phone_number=phone_number,
            code_hash=hash_code(challenge_id, phone_number, code),
            expires_at=now + ttl,
            requested_ip=ip,
        )

    message = settings.OTP_MESSAGE_TEMPLATE.format(code=code, minutes=max(1, settings.OTP_TTL_SECONDS // 60))
    try:
        get_sms_backend().send(phone_number, message)
    except SMSDeliveryError as exc:
        challenge.delete()  # a code nobody received must not start the cooldown
        logger.error("SMS delivery failed for %s: %s", mask_phone(phone_number), exc)
        raise SMSUnavailable() from exc

    logger.info("OTP issued for %s", mask_phone(phone_number))
    return OTPIssued(expires_in=settings.OTP_TTL_SECONDS, resend_in=settings.OTP_RESEND_COOLDOWN_SECONDS)


def verify_otp(phone_number: str, code: str) -> tuple[User, bool]:
    """Validate `code`; returns (user, created). Raises InvalidOTP / AccountDisabled."""
    now = timezone.now()
    outcome: User | None = None
    created = False

    with transaction.atomic():
        _lock_phone(phone_number)
        challenge = (
            OTPChallenge.objects.select_for_update()
            .filter(phone_number=phone_number, consumed_at__isnull=True, expires_at__gt=now)
            .order_by("-created_at")
            .first()
        )
        if challenge is not None:
            if challenge.attempts >= settings.OTP_MAX_VERIFY_ATTEMPTS:
                challenge.consumed_at = now
                challenge.save(update_fields=["consumed_at"])
            else:
                challenge.attempts += 1
                expected = hash_code(challenge.id, phone_number, code)
                if constant_time_compare(expected, challenge.code_hash):
                    challenge.consumed_at = now
                    challenge.save(update_fields=["attempts", "consumed_at"])
                    outcome, created = User.objects.get_or_create(phone_number=phone_number)
                else:
                    if challenge.attempts >= settings.OTP_MAX_VERIFY_ATTEMPTS:
                        challenge.consumed_at = now  # burn the code
                        logger.warning("OTP burned after too many attempts for %s", mask_phone(phone_number))
                    challenge.save(update_fields=["attempts", "consumed_at"])
    # Raised outside the transaction so the attempt counter is persisted.
    if outcome is None:
        raise InvalidOTP()
    if not outcome.is_active:
        logger.warning("Login attempt on disabled account %s", mask_phone(phone_number))
        raise AccountDisabled()
    return outcome, created
