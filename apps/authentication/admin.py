from django.contrib import admin

from .models import OTPChallenge


@admin.register(OTPChallenge)
class OTPChallengeAdmin(admin.ModelAdmin):
    """Read-only audit view; hashes are never useful and are hidden."""

    list_display = ("phone_number", "created_at", "expires_at", "attempts", "consumed_at")
    search_fields = ("phone_number",)
    exclude = ("code_hash",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
