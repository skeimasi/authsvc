from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

from .models import User, UserProfile
from .phone import normalize_phone_number


class _PhoneCleanMixin:
    def clean_phone_number(self):
        return normalize_phone_number(self.cleaned_data["phone_number"])


class UserCreationForm(_PhoneCleanMixin, AdminUserCreationForm):
    class Meta:
        model = User
        fields = ("phone_number",)


class UserChangeFormCustom(_PhoneCleanMixin, UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


class ProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    form = UserChangeFormCustom
    add_form = UserCreationForm
    inlines = [ProfileInline]
    ordering = ("-date_joined",)
    list_display = ("phone_number", "is_active", "is_staff", "date_joined")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("phone_number", "profile__first_name", "profile__last_name", "profile__email")
    readonly_fields = ("date_joined", "last_login")

    def get_inline_instances(self, request, obj=None):
        # The profile is created automatically with the user (post_save signal); showing the
        # inline on the add page would try to insert a second one.
        return super().get_inline_instances(request, obj) if obj else []
    fieldsets = (
        (None, {"fields": ("phone_number", "password")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("phone_number", "usable_password", "password1", "password2")}),
    )

