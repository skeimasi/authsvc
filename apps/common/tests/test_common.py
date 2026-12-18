import os
import subprocess
import sys
from io import StringIO
from pathlib import Path
from unittest import mock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError

ROOT = Path(__file__).resolve().parents[3]


class TestHealth:
    def test_live(self, client):
        r = client.get("/health/live/")
        assert r.status_code == 200 and r.json() == {"status": "ok"}

    def test_ready_checks_database_and_cache(self, client):
        r = client.get("/health/ready/")
        assert r.status_code == 200 and r.json()["checks"] == {"database": "ok", "cache": "ok"}

    def test_ready_returns_503_without_leaking_details(self, client):
        with mock.patch("apps.common.views.connection.cursor", side_effect=OperationalError("secret-host:5432")):
            r = client.get("/health/ready/")
        assert r.status_code == 503
        assert r.json()["checks"]["database"] == "unavailable" and "secret-host" not in r.content.decode()

    def test_health_not_cached(self, client):
        assert "no-cache" in client.get("/health/live/")["Cache-Control"]


class TestRequestIdAndErrors:
    def test_request_id_generated(self, client):
        assert len(client.get("/health/live/")["X-Request-ID"]) == 32

    def test_valid_inbound_request_id_is_kept(self, client):
        assert client.get("/health/live/", HTTP_X_REQUEST_ID="trace-12345678")["X-Request-ID"] == "trace-12345678"

    def test_malicious_request_id_replaced(self, client):
        r = client.get("/health/live/", HTTP_X_REQUEST_ID="a\r\nSet-Cookie: x=1")
        assert "Set-Cookie" not in r["X-Request-ID"] and len(r["X-Request-ID"]) == 32

    def test_error_body_matches_header_request_id(self, client):
        r = client.get("/api/v1/auth/me/")
        assert r.json()["error"]["request_id"] == r["X-Request-ID"]

    def test_404_is_json(self, client):
        r = client.get("/nope/")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"

    def test_unhandled_exception_returns_generic_500(self, client):
        with mock.patch("apps.authentication.views.services.request_otp", side_effect=RuntimeError("db password=hunter2")):
            r = client.post("/api/v1/auth/otp/request/", {"phone_number": "+31612345678"}, format="json")
        assert r.status_code == 500
        assert r.json()["error"]["code"] == "server_error" and "hunter2" not in r.content.decode()


class TestSecurityHeaders:
    def test_nosniff_and_frame_options(self, client):
        r = client.get("/health/live/")
        assert r["X-Content-Type-Options"] == "nosniff" and r["X-Frame-Options"] == "DENY"


class TestLogging:
    def test_otp_never_logged(self, client, caplog, last_code):
        import logging

        caplog.set_level(logging.DEBUG)
        client.post("/api/v1/auth/otp/request/", {"phone_number": "+31612345678"}, format="json")
        code = last_code()
        client.post("/api/v1/auth/otp/verify/", {"phone_number": "+31612345678", "code": code}, format="json")
        text = caplog.text
        assert code not in text and "+31612345678" not in text
        assert "sessionid" not in text

    def test_mask_phone(self):
        from apps.common.logging import mask_phone

        assert mask_phone("+31612345678") == "+316******78"


class TestMigrateSafe:
    def test_check_reports_up_to_date(self):
        out = StringIO()
        call_command("migrate_safe", "--check", stdout=out)
        assert "No pending migrations" in out.getvalue()

    def test_idempotent_apply(self):
        out = StringIO()
        call_command("migrate_safe", stdout=out)
        assert "Database is up to date" in out.getvalue()

    def test_clear_error_when_database_unreachable(self):
        with mock.patch("django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection",
                        side_effect=OperationalError("connection refused")):
            with pytest.raises(CommandError, match="Cannot connect to the database"):
                call_command("migrate_safe", stdout=StringIO())


def _run(code: str, env_overrides: dict, settings_module="config.settings.production"):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "DATABASE_", "REDIS_", "SMS_", "CSRF_", "CORS_"))}
    env.update({"DJANGO_IGNORE_DOTENV": "1", "DJANGO_SETTINGS_MODULE": settings_module, "PATH": os.environ["PATH"]})
    env.update(env_overrides)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)


GOOD_ENV = {
    "DJANGO_SECRET_KEY": "p" * 20 + "q" * 20 + "r" * 20 + "x7#Zk",
    "DJANGO_ALLOWED_HOSTS": "api.example.com",
    "DATABASE_URL": "postgres://u:p@db:5432/d",
    "CSRF_TRUSTED_ORIGINS": "https://app.example.com",
    "CORS_ALLOWED_ORIGINS": "https://app.example.com",
    "REDIS_URL": "redis://:pw@redis:6379/0",
    "SMS_BACKEND": "apps.authentication.sms.backends.http.HTTPGatewaySMSBackend",
    "SMS_HTTP_URL": "https://sms.example.com/send",
    "SMS_HTTP_API_KEY": "key",
}


class TestProductionSettings:
    def test_valid_configuration_loads_and_is_hardened(self):
        code = (
            "from django.conf import settings as s;"
            "assert s.DEBUG is False;"
            "assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE and s.SESSION_COOKIE_HTTPONLY and s.CSRF_COOKIE_HTTPONLY;"
            "assert s.SECURE_SSL_REDIRECT and s.SECURE_HSTS_SECONDS >= 31536000;"
            "assert s.SECURE_PROXY_SSL_HEADER == ('HTTP_X_FORWARDED_PROTO','https');"
            "assert s.CACHES['default']['BACKEND'].endswith('RedisCache');"
            "assert s.CORS_ALLOW_ALL_ORIGINS is False and s.X_FRAME_OPTIONS == 'DENY';"
            "assert s.LOGGING['handlers']['stdout']['formatter'] == 'json';"
            "print('OK')"
        )
        r = _run(code, GOOD_ENV)
        assert r.returncode == 0 and "OK" in r.stdout, r.stderr

    @pytest.mark.parametrize(
        "missing",
        ["DJANGO_SECRET_KEY", "DJANGO_ALLOWED_HOSTS", "DATABASE_URL", "CSRF_TRUSTED_ORIGINS", "REDIS_URL"],
    )
    def test_missing_required_variable_fails_fast_with_clear_message(self, missing):
        env = {k: v for k, v in GOOD_ENV.items() if k != missing}
        r = _run("import django.conf as c; c.settings.DEBUG", env)
        assert r.returncode != 0
        assert missing in r.stderr or "DATABASE_URL" in r.stderr

    @pytest.mark.parametrize(
        "override,fragment",
        [
            ({"DJANGO_SECRET_KEY": "short"}, "DJANGO_SECRET_KEY"),
            ({"DJANGO_ALLOWED_HOSTS": "*"}, "must not contain"),
            ({"SMS_BACKEND": "apps.authentication.sms.backends.console.ConsoleSMSBackend"}, "development-only"),
            ({"CSRF_TRUSTED_ORIGINS": "http://insecure.example.com"}, "https://"),
            ({"DATABASE_URL": "sqlite:///db.sqlite3"}, "PostgreSQL"),
        ],
    )
    def test_unsafe_values_rejected(self, override, fragment):
        r = _run("import django.conf as c; c.settings.DEBUG", {**GOOD_ENV, **override})
        assert r.returncode != 0 and fragment in r.stderr

    def test_django_deploy_check_only_reports_known_hsts_advisories(self):
        """`check --deploy` must be clean except the two HSTS opt-ins we deliberately leave off by
        default (include-subdomains / preload are irreversible, domain-wide commitments)."""
        r = subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--settings=config.settings.production"],
            cwd=ROOT, capture_output=True, text=True,
            env={"PATH": os.environ["PATH"], "DJANGO_IGNORE_DOTENV": "1", **GOOD_ENV},
        )
        import re

        reported = set(re.findall(r"\((\w+\.W?\d+|\w+\.\w+)\)", r.stdout + r.stderr))
        assert reported <= {"security.W005", "security.W021"}, r.stdout + r.stderr

    def test_deploy_check_is_fully_clean_with_hsts_opt_ins(self):
        r = subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING",
             "--settings=config.settings.production"],
            cwd=ROOT, capture_output=True, text=True,
            env={"PATH": os.environ["PATH"], "DJANGO_IGNORE_DOTENV": "1", **GOOD_ENV,
                 "SECURE_HSTS_INCLUDE_SUBDOMAINS": "true", "SECURE_HSTS_PRELOAD": "true"},
        )
        assert r.returncode == 0, r.stdout + r.stderr


class TestRequestLogContext:
    def test_access_log_carries_request_id_and_no_query_string(self, client, caplog):
        import logging

        caplog.set_level(logging.INFO, logger="apps.request")
        r = client.get("/health/live/?phone=%2B31612345678")
        client.get("/api/v1/auth/me/?search=%2B31612345678")
        records = [rec for rec in caplog.records if rec.name == "apps.request"]
        assert records and all(getattr(rec, "request_id", "-") != "-" for rec in records)
        assert records[-1].http_path == "/api/v1/auth/me/"
        assert "31612345678" not in caplog.text
        assert r["X-Request-ID"]

    def test_filter_strips_django_request_object_and_recovers_id(self):
        import logging

        from apps.common.logging import RequestIDFilter

        class Req:
            request_id = "abc12345"

        record = logging.LogRecord("django.request", logging.WARNING, "f", 1, "Bad Request", (), None)
        record.request = Req()
        assert RequestIDFilter().filter(record) is True
        assert record.request_id == "abc12345" and not hasattr(record, "request")
        # A second handler (stderr) filters the same record: the resolved id must survive.
        assert RequestIDFilter().filter(record) is True and record.request_id == "abc12345"
