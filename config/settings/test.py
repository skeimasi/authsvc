"""Test settings. Still PostgreSQL (DATABASE_URL); pytest-django creates `test_<name>`."""

from .local import *  # noqa: F401,F403
from .local import REST_FRAMEWORK

SECRET_KEY = "test-secret-key-test-secret-key-test-secret-key-1234567890"
DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SMS_BACKEND = "apps.authentication.sms.backends.memory.MemorySMSBackend"
LOG_LEVEL = "WARNING"

# Generous defaults so unrelated tests never trip the throttles; throttle tests lower them.
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "anon": "100000/min",
    "user": "100000/min",
    "otp_request": "100000/min",
    "otp_verify": "100000/min",
}
