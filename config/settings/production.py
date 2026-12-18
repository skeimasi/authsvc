"""Production settings. Fails fast with a clear message if essential config is missing."""

import os

from django.core.exceptions import ImproperlyConfigured

os.environ.setdefault("LOG_FORMAT", "json")  # structured logs by default; must precede base import

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False  # not configurable in production


def _required(name: str) -> str:
    value = env.str(name, default="").strip()
    if not value:
        raise ImproperlyConfigured(f"Missing required environment variable: {name}")
    return value


SECRET_KEY = _required("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure") or "insecure" in SECRET_KEY.lower():
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is too short or looks like a placeholder. Generate one with: "
        'python -c "from django.core.management.utils import get_random_secret_key as g; print(g())" '
        "(use at least 50 characters)."
    )

ALLOWED_HOSTS = [h.strip() for h in _required("DJANGO_ALLOWED_HOSTS").split(",") if h.strip()]
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must not contain '*'.")
# Local container health checks call gunicorn directly with a loopback Host header.
ALLOWED_HOSTS += [h for h in ("127.0.0.1",) if h not in ALLOWED_HOSTS]

_required("DATABASE_URL")
CSRF_TRUSTED_ORIGINS = [o.strip() for o in _required("CSRF_TRUSTED_ORIGINS").split(",") if o.strip()]
for _origin in CSRF_TRUSTED_ORIGINS:
    if not _origin.startswith("https://"):
        raise ImproperlyConfigured(f"CSRF_TRUSTED_ORIGINS entries must be https:// origins, got: {_origin}")
for _origin in CORS_ALLOWED_ORIGINS:  # noqa: F405
    if not _origin.startswith("https://"):
        raise ImproperlyConfigured(f"CORS_ALLOWED_ORIGINS entries must be https:// origins, got: {_origin}")

# --- SMS: the development console backend is forbidden in production -------
if SMS_BACKEND.endswith(("ConsoleSMSBackend", "MemorySMSBackend")):  # noqa: F405
    raise ImproperlyConfigured(
        "SMS_BACKEND is a development-only backend. Set SMS_BACKEND to a real provider backend "
        "(e.g. apps.authentication.sms.backends.http.HTTPGatewaySMSBackend) and its credentials."
    )
if SMS_BACKEND.endswith("HTTPGatewaySMSBackend"):  # noqa: F405
    _required("SMS_HTTP_URL")
    _required("SMS_HTTP_API_KEY")

# --- Cache (shared rate-limit counters across workers) -----------------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": _required("REDIS_URL"),
        "KEY_PREFIX": "authsvc",
    }
}

# --- Transport security -------------------------------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^health/"]
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}  # noqa: F405
