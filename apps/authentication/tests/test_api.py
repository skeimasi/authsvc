import pytest
from django.contrib.sessions.models import Session
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.models import User
from apps.authentication.models import OTPChallenge
from apps.authentication.sms.backends.memory import MemorySMSBackend

CSRF = "/api/v1/auth/csrf/"
REQUEST = "/api/v1/auth/otp/request/"
VERIFY = "/api/v1/auth/otp/verify/"
LOGOUT = "/api/v1/auth/logout/"
ME = "/api/v1/auth/me/"


def browser_client(csrf_client):
    """Do what a browser SPA does: fetch the CSRF token first and send it on every POST."""
    token = csrf_client.get(CSRF).json()["csrf_token"]
    csrf_client.defaults["HTTP_X_CSRFTOKEN"] = token
    return csrf_client


def login(c, phone, last_code):
    assert c.post(REQUEST, {"phone_number": phone}, format="json").status_code == 202
    return c.post(VERIFY, {"phone_number": phone, "code": last_code()}, format="json")


class TestOTPRequest:
    def test_accepts_valid_number(self, client, phone):
        r = client.post(REQUEST, {"phone_number": "+31 6 1234 5678"}, format="json")
        assert r.status_code == 202
        assert r.json()["expires_in"] == 300 and r.json()["resend_in"] == 60
        assert MemorySMSBackend.outbox[0][0] == phone

    def test_response_never_contains_the_code(self, client, phone, last_code):
        r = client.post(REQUEST, {"phone_number": phone}, format="json")
        assert last_code() not in r.content.decode()

    def test_same_response_for_known_and_unknown_numbers(self, client, user, phone, other_phone):
        known = client.post(REQUEST, {"phone_number": phone}, format="json")
        unknown = client.post(REQUEST, {"phone_number": other_phone}, format="json")
        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()

    @pytest.mark.parametrize("payload", [{}, {"phone_number": ""}, {"phone_number": "abc"}, {"phone_number": 123}])
    def test_validation_errors(self, client, payload):
        r = client.post(REQUEST, payload, format="json")
        assert r.status_code == 400
        body = r.json()["error"]
        assert body["code"] == "validation_error" and "phone_number" in body["details"] and body["request_id"]

    def test_cooldown_returns_429_with_retry_after(self, client, phone):
        client.post(REQUEST, {"phone_number": phone}, format="json")
        r = client.post(REQUEST, {"phone_number": phone}, format="json")
        assert r.status_code == 429
        assert int(r["Retry-After"]) >= 1
        assert r.json()["error"]["details"]["retry_after"] >= 1

    def test_ip_throttle(self, client, monkeypatch):
        monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "otp_request", "2/min")
        codes = [client.post(REQUEST, {"phone_number": p}, format="json").status_code
                 for p in ("+31611111111", "+31622222222", "+31633333333")]
        assert codes == [202, 202, 429]

    def test_gateway_outage_returns_503(self, client, phone):
        MemorySMSBackend.fail = True
        r = client.post(REQUEST, {"phone_number": phone}, format="json")
        assert r.status_code == 503 and r.json()["error"]["code"] == "sms_unavailable"

    def test_get_not_allowed(self, client):
        assert client.get(REQUEST).status_code == 405


class TestOTPVerifyAndLogin:
    def test_registration_returns_201_and_session(self, client, phone, last_code):
        r = login(client, phone, last_code)
        assert r.status_code == 201
        body = r.json()
        assert body["created"] is True and body["user"]["phone_number"] == phone and body["csrf_token"]
        assert client.get(ME).json()["phone_number"] == phone

    def test_existing_user_returns_200(self, client, user, phone, last_code):
        r = login(client, phone, last_code)
        assert r.status_code == 200 and r.json()["created"] is False and r.json()["user"]["id"] == str(user.pk)

    def test_wrong_code_400_generic(self, client, phone):
        client.post(REQUEST, {"phone_number": phone}, format="json")
        r = client.post(VERIFY, {"phone_number": phone, "code": "000000"}, format="json")
        assert r.status_code in (400,)
        assert r.json()["error"]["code"] == "invalid_code"
        assert "sessionid" not in r.cookies

    def test_wrong_length_code_rejected(self, client, phone):
        r = client.post(VERIFY, {"phone_number": phone, "code": "123"}, format="json")
        assert r.status_code == 400

    def test_unknown_number_same_error_as_wrong_code(self, client, phone, other_phone):
        client.post(REQUEST, {"phone_number": phone}, format="json")
        a = client.post(VERIFY, {"phone_number": phone, "code": "000000"}, format="json").json()["error"]
        b = client.post(VERIFY, {"phone_number": other_phone, "code": "000000"}, format="json").json()["error"]
        assert a["code"] == b["code"] and a["message"] == b["message"]

    def test_brute_force_locks_out_code(self, client, phone, last_code, settings):
        client.post(REQUEST, {"phone_number": phone}, format="json")
        real = last_code()
        wrong = "000000" if real != "000000" else "111111"
        for _ in range(settings.OTP_MAX_VERIFY_ATTEMPTS):
            assert client.post(VERIFY, {"phone_number": phone, "code": wrong}, format="json").status_code == 400
        r = client.post(VERIFY, {"phone_number": phone, "code": real}, format="json")
        assert r.status_code == 400
        assert not User.objects.filter(phone_number=phone).exists()

    def test_verify_ip_throttle(self, client, phone, monkeypatch):
        monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "otp_verify", "3/min")
        statuses = [client.post(VERIFY, {"phone_number": phone, "code": "000000"}, format="json").status_code
                    for _ in range(4)]
        assert statuses == [400, 400, 400, 429]

    def test_inactive_user_gets_403_and_no_session(self, client, user, phone, last_code):
        user.is_active = False
        user.save()
        r = login(client, phone, last_code)
        assert r.status_code == 403 and r.json()["error"]["code"] == "account_disabled"
        assert client.get(ME).status_code == 401


class TestSessionSecurity:
    def test_session_cookie_flags(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        r = login(c, phone, last_code)
        cookie = r.cookies["sessionid"]
        assert cookie["httponly"] is True
        assert cookie["samesite"] == "Lax"
        assert int(cookie["max-age"]) == 60 * 60 * 24 * 7

    def test_session_id_never_in_body_or_headers(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        r = login(c, phone, last_code)
        sid = r.cookies["sessionid"].value
        assert sid not in r.content.decode()
        assert all(sid not in str(v) for k, v in r.items() if k.lower() != "set-cookie")

    def test_csrf_cookie_is_httponly(self, csrf_client):
        r = csrf_client.get(CSRF)
        assert r.cookies["csrftoken"]["httponly"] is True and r.json()["csrf_token"]

    def test_session_rotated_on_login_prevents_fixation(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        # Attacker plants a known pre-login session.
        session = c.session
        session["planted"] = "x"
        session.save()
        c.cookies["sessionid"] = session.session_key
        before = session.session_key
        r = login(c, phone, last_code)
        after = r.cookies["sessionid"].value
        assert after != before
        assert not Session.objects.filter(session_key=before).exists()

    def test_csrf_token_rotates_on_login(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        old = c.defaults["HTTP_X_CSRFTOKEN"]
        r = login(c, phone, last_code)
        assert r.json()["csrf_token"] != old

    def test_logout_destroys_session(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        r = login(c, phone, last_code)
        c.defaults["HTTP_X_CSRFTOKEN"] = r.json()["csrf_token"]
        sid = c.cookies["sessionid"].value
        assert c.post(LOGOUT).status_code == 204
        assert not Session.objects.filter(session_key=sid).exists()
        assert c.get(ME).status_code == 401

    def test_logout_requires_authentication(self, client):
        assert client.post(LOGOUT).status_code == 401

    def test_old_session_dead_after_logout_even_if_replayed(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        r = login(c, phone, last_code)
        c.defaults["HTTP_X_CSRFTOKEN"] = r.json()["csrf_token"]
        stolen = c.cookies["sessionid"].value
        c.post(LOGOUT)
        c.cookies["sessionid"] = stolen
        assert c.get(ME).status_code == 401

    def test_deactivated_user_session_stops_working(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        login(c, phone, last_code)
        User.objects.filter(phone_number=phone).update(is_active=False)
        assert c.get(ME).status_code == 401

    def test_session_expires(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        login(c, phone, last_code)
        from datetime import timedelta
        from django.utils import timezone
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        assert c.get(ME).status_code == 401


class TestCSRF:
    def test_otp_request_without_csrf_token_is_forbidden(self, csrf_client, phone):
        r = csrf_client.post(REQUEST, {"phone_number": phone}, format="json")
        assert r.status_code == 403
        assert len(MemorySMSBackend.outbox) == 0

    def test_otp_verify_without_csrf_token_is_forbidden(self, csrf_client, phone):
        r = csrf_client.post(VERIFY, {"phone_number": phone, "code": "123456"}, format="json")
        assert r.status_code == 403

    def test_bad_csrf_token_forbidden(self, csrf_client, phone):
        csrf_client.get(CSRF)
        csrf_client.defaults["HTTP_X_CSRFTOKEN"] = "x" * 64
        assert csrf_client.post(REQUEST, {"phone_number": phone}, format="json").status_code == 403

    def test_valid_csrf_token_accepted(self, csrf_client, phone):
        c = browser_client(csrf_client)
        assert c.post(REQUEST, {"phone_number": phone}, format="json").status_code == 202

    def test_authenticated_unsafe_request_needs_csrf(self, csrf_client, phone, last_code):
        c = browser_client(csrf_client)
        login(c, phone, last_code)  # token rotated; the old header value is now stale
        assert c.post(LOGOUT).status_code == 403
        assert c.get(ME).status_code == 200  # safe methods unaffected

    def test_unauthenticated_me_is_401_not_403(self, client):
        r = client.get(ME)
        assert r.status_code == 401 and r["WWW-Authenticate"] == "Session"
        assert r.json()["error"]["code"] == "not_authenticated"


class TestSelfDeactivation:
    def test_delete_me_deactivates_and_logs_out(self, auth_client, user):
        assert auth_client.delete(ME).status_code == 204
        user.refresh_from_db()
        assert user.is_active is False


class TestCORS:
    def test_allowed_origin_gets_credentials_header(self, client):
        r = client.get(CSRF, HTTP_ORIGIN="http://localhost:3000")
        assert r["Access-Control-Allow-Origin"] == "http://localhost:3000"
        assert r["Access-Control-Allow-Credentials"] == "true"

    def test_unknown_origin_gets_no_cors_headers(self, client):
        r = client.get(CSRF, HTTP_ORIGIN="https://evil.example")
        assert "Access-Control-Allow-Origin" not in r


def test_otp_challenge_has_no_plaintext_column():
    assert not [f.name for f in OTPChallenge._meta.get_fields() if f.name in ("code", "otp", "plain")]
