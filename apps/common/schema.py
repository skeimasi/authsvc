from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class CSRFEnforcedSessionScheme(OpenApiAuthenticationExtension):
    """Documents our session-cookie authentication in the OpenAPI schema."""

    target_class = "apps.common.authentication.CSRFEnforcedSessionAuthentication"
    name = "sessionAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": settings.SESSION_COOKIE_NAME,
            "description": "HttpOnly session cookie set by POST /auth/otp/verify/. "
            "Unsafe methods also need the X-CSRFToken header (see GET /auth/csrf/).",
        }
