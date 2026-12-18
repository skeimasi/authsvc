import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .exceptions import error_payload

logger = logging.getLogger(__name__)


@never_cache
@require_GET
def live(request):
    """Liveness: the process is up and serving. Touches no external service."""
    return JsonResponse({"status": "ok"})


@never_cache
@require_GET
def ready(request):
    """Readiness: database and cache are reachable. 503 otherwise (no internals leaked)."""
    checks = {}
    healthy = True

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks["database"] = "ok"
    except Exception:
        logger.exception("Readiness check failed: database")
        checks["database"] = "unavailable"
        healthy = False

    try:
        cache.set("health:probe", "1", 5)
        checks["cache"] = "ok" if cache.get("health:probe") == "1" else "unavailable"
        healthy = healthy and checks["cache"] == "ok"
    except Exception:
        logger.exception("Readiness check failed: cache")
        checks["cache"] = "unavailable"
        healthy = False

    return JsonResponse(
        {"status": "ok" if healthy else "unavailable", "checks": checks},
        status=200 if healthy else 503,
    )


def not_found(request, exception=None):
    return JsonResponse(error_payload("not_found", "Not found."), status=404)


def server_error(request):
    return JsonResponse(error_payload("server_error", "An unexpected error occurred."), status=500)
