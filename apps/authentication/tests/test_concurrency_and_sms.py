import io
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from rest_framework.exceptions import Throttled

from apps.authentication import services
from apps.authentication.exceptions import InvalidOTP
from apps.authentication.models import OTPChallenge
from apps.authentication.sms import SMSDeliveryError, get_sms_backend
from apps.authentication.sms.backends.console import ConsoleSMSBackend
from apps.authentication.sms.backends.http import HTTPGatewaySMSBackend
from apps.authentication.sms.backends.memory import MemorySMSBackend


@pytest.mark.django_db(transaction=True)
class TestConcurrency:
    def test_parallel_requests_for_one_number_send_exactly_one_sms(self, phone):
        def attempt(_):
            try:
                services.request_otp(phone)
                return "sent"
            except Throttled:
                return "throttled"
            finally:
                connection.close()

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(attempt, range(8)))
        assert results.count("sent") == 1 and results.count("throttled") == 7
        assert len(MemorySMSBackend.outbox) == 1
        assert OTPChallenge.objects.filter(phone_number=phone).count() == 1

    def test_parallel_guesses_cannot_exceed_attempt_limit(self, phone, last_code, settings):
        services.request_otp(phone)
        real = last_code()
        wrong = "000000" if real != "000000" else "111111"

        def guess(_):
            try:
                services.verify_otp(phone, wrong)
            except InvalidOTP:
                pass
            finally:
                connection.close()

        with ThreadPoolExecutor(12) as pool:
            list(pool.map(guess, range(12)))
        challenge = OTPChallenge.objects.get(phone_number=phone)
        assert challenge.attempts == settings.OTP_MAX_VERIFY_ATTEMPTS  # no lost updates, no extra guesses
        assert challenge.consumed_at is not None
        with pytest.raises(InvalidOTP):
            services.verify_otp(phone, real)


class TestSMSBackends:
    def test_backend_is_selected_from_settings(self):
        assert isinstance(get_sms_backend(), MemorySMSBackend)

    def test_console_backend_refuses_to_run_without_debug(self, settings):
        settings.DEBUG = False
        with pytest.raises(ImproperlyConfigured):
            ConsoleSMSBackend()

    def test_console_backend_prints_to_stdout_not_logs(self, settings, capsys, caplog):
        settings.DEBUG = True
        ConsoleSMSBackend().send("+31612345678", "code 123456")
        assert "123456" in capsys.readouterr().out
        assert "123456" not in caplog.text

    def test_http_backend_requires_https_and_credentials(self, settings):
        settings.SMS_HTTP_URL, settings.SMS_HTTP_API_KEY = "", ""
        with pytest.raises(ImproperlyConfigured):
            HTTPGatewaySMSBackend()
        settings.SMS_HTTP_URL, settings.SMS_HTTP_API_KEY = "http://insecure.example/send", "k"
        with pytest.raises(ImproperlyConfigured):
            HTTPGatewaySMSBackend()

    @pytest.fixture
    def http_backend(self, settings):
        settings.SMS_HTTP_URL, settings.SMS_HTTP_API_KEY, settings.SMS_HTTP_SENDER = (
            "https://sms.example.com/send", "super-secret-key", "ACME")
        return HTTPGatewaySMSBackend()

    def test_http_backend_sends_expected_request(self, http_backend):
        ok = mock.MagicMock(status=202)
        ok.__enter__.return_value = ok
        with mock.patch("urllib.request.urlopen", return_value=ok) as urlopen:
            http_backend.send("+31612345678", "hello")
        request = urlopen.call_args.args[0]
        assert request.full_url == "https://sms.example.com/send"
        assert request.get_header("Authorization") == "Bearer super-secret-key"
        assert b'"to": "+31612345678"' in request.data
        assert urlopen.call_args.kwargs["timeout"] == 5

    @pytest.mark.parametrize(
        "error",
        [urllib.error.HTTPError("u", 500, "boom", {}, io.BytesIO()), urllib.error.URLError("dns"), TimeoutError()],
    )
    def test_http_backend_wraps_failures_without_leaking_payload(self, http_backend, error):
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with pytest.raises(SMSDeliveryError) as exc:
                http_backend.send("+31612345678", "your code is 123456")
        text = str(exc.value) + repr(exc.value.__cause__)
        assert "123456" not in str(exc.value) and "super-secret-key" not in text
