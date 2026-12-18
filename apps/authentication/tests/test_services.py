from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import Throttled

from apps.accounts.models import User
from apps.authentication import services
from apps.authentication.exceptions import AccountDisabled, InvalidOTP, SMSUnavailable
from apps.authentication.models import OTPChallenge
from apps.authentication.sms.backends.memory import MemorySMSBackend


def age_challenges(phone, seconds):
    """Pretend the challenges were created `seconds` ago."""
    OTPChallenge.objects.filter(phone_number=phone).update(
        created_at=timezone.now() - timedelta(seconds=seconds),
        expires_at=timezone.now() - timedelta(seconds=seconds) + timedelta(seconds=300),
    )


class TestGeneration:
    def test_code_has_configured_length_and_is_numeric(self):
        for _ in range(200):
            code = services.generate_code()
            assert len(code) == 6 and code.isdigit()

    def test_leading_zeros_preserved(self, monkeypatch):
        monkeypatch.setattr(services.secrets, "randbelow", lambda n: 42)
        assert services.generate_code() == "000042"

    def test_codes_are_not_constant(self):
        assert len({services.generate_code() for _ in range(50)}) > 40

    def test_code_never_stored_in_plaintext(self, phone, last_code):
        services.request_otp(phone)
        code = last_code()
        challenge = OTPChallenge.objects.get(phone_number=phone)
        assert code not in challenge.code_hash
        assert challenge.code_hash != code and len(challenge.code_hash) == 64
        stored = " ".join(str(v) for v in OTPChallenge.objects.filter(phone_number=phone).values().first().values())
        assert code not in stored.replace(challenge.code_hash, "")

    def test_hash_depends_on_challenge_and_phone(self, phone):
        import uuid

        cid = uuid.uuid4()
        assert services.hash_code(cid, phone, "123456") == services.hash_code(cid, phone, "123456")
        assert services.hash_code(cid, phone, "123456") != services.hash_code(uuid.uuid4(), phone, "123456")
        assert services.hash_code(cid, phone, "123456") != services.hash_code(cid, "+31600000000", "123456")


class TestIssuing:
    def test_sms_sent_to_normalised_number(self, phone):
        result = services.request_otp(phone)
        assert MemorySMSBackend.outbox[0][0] == phone
        assert result.expires_in == 300 and result.resend_in == 60

    def test_new_code_invalidates_previous(self, phone, last_code):
        services.request_otp(phone)
        first = last_code()
        age_challenges(phone, 120)
        services.request_otp(phone)
        second = last_code()
        if first != second:
            with pytest.raises(InvalidOTP):
                services.verify_otp(phone, first)
        user, _ = services.verify_otp(phone, second)
        assert user.phone_number == phone

    def test_resend_cooldown_enforced(self, phone):
        services.request_otp(phone)
        with pytest.raises(Throttled) as exc:
            services.request_otp(phone)
        assert 1 <= exc.value.wait <= 60
        assert len(MemorySMSBackend.outbox) == 1

    def test_resend_allowed_after_cooldown(self, phone):
        services.request_otp(phone)
        age_challenges(phone, 61)
        services.request_otp(phone)
        assert len(MemorySMSBackend.outbox) == 2

    def test_hourly_cap_enforced(self, phone, settings):
        settings.OTP_MAX_REQUESTS_PER_HOUR = 3
        for _ in range(3):
            services.request_otp(phone)
            age_challenges(phone, 120)  # past cooldown, still inside the hour
        with pytest.raises(Throttled) as exc:
            services.request_otp(phone)
        assert exc.value.wait > 60
        assert len(MemorySMSBackend.outbox) == 3

    def test_limits_are_per_phone(self, phone, other_phone):
        services.request_otp(phone)
        services.request_otp(other_phone)
        assert len(MemorySMSBackend.outbox) == 2

    def test_gateway_failure_discards_code_and_does_not_start_cooldown(self, phone):
        MemorySMSBackend.fail = True
        with pytest.raises(SMSUnavailable):
            services.request_otp(phone)
        assert not OTPChallenge.objects.filter(phone_number=phone).exists()
        MemorySMSBackend.fail = False
        services.request_otp(phone)
        assert len(MemorySMSBackend.outbox) == 1


class TestVerification:
    def test_correct_code_creates_user(self, phone, last_code):
        services.request_otp(phone)
        user, created = services.verify_otp(phone, last_code())
        assert created and user.phone_number == phone and User.objects.count() == 1

    def test_existing_user_not_recreated(self, user, phone, last_code):
        services.request_otp(phone)
        found, created = services.verify_otp(phone, last_code())
        assert not created and found.pk == user.pk

    def test_code_is_single_use(self, phone, last_code):
        services.request_otp(phone)
        code = last_code()
        services.verify_otp(phone, code)
        with pytest.raises(InvalidOTP):
            services.verify_otp(phone, code)

    def test_wrong_code_rejected_and_counted(self, phone, last_code):
        services.request_otp(phone)
        code = last_code()
        wrong = "000000" if code != "000000" else "111111"
        with pytest.raises(InvalidOTP):
            services.verify_otp(phone, wrong)
        assert OTPChallenge.objects.get(phone_number=phone).attempts == 1
        assert not User.objects.filter(phone_number=phone).exists()

    def test_code_burned_after_max_attempts_even_if_correct_afterwards(self, phone, last_code, settings):
        services.request_otp(phone)
        code = last_code()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(settings.OTP_MAX_VERIFY_ATTEMPTS):
            with pytest.raises(InvalidOTP):
                services.verify_otp(phone, wrong)
        with pytest.raises(InvalidOTP):  # brute force stopped: the right code no longer works
            services.verify_otp(phone, code)
        assert not User.objects.filter(phone_number=phone).exists()

    def test_expired_code_rejected(self, phone, last_code):
        services.request_otp(phone)
        OTPChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        with pytest.raises(InvalidOTP):
            services.verify_otp(phone, last_code())

    def test_no_challenge_gives_same_error(self, phone):
        with pytest.raises(InvalidOTP):
            services.verify_otp(phone, "123456")

    def test_inactive_user_cannot_log_in(self, user, phone, last_code):
        user.is_active = False
        user.save()
        services.request_otp(phone)
        with pytest.raises(AccountDisabled):
            services.verify_otp(phone, last_code())

    def test_code_for_other_phone_is_useless(self, phone, other_phone, last_code):
        services.request_otp(phone)
        services.request_otp(other_phone)
        with pytest.raises(InvalidOTP):
            services.verify_otp(other_phone, last_code(phone))
