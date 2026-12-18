from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

urlpatterns = [
    path("health/", include("apps.common.urls")),
    path(settings.ADMIN_URL, admin.site.urls),
    # --- API v1 ---
    path("api/v1/auth/", include("apps.authentication.urls")),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/v1/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

handler404 = "apps.common.views.not_found"
handler500 = "apps.common.views.server_error"
