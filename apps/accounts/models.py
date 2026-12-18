import uuid

from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.utils import timezone

from .managers import UserManager
from .phone import E164_REGEX, validate_e164


class User(AbstractBaseUser, PermissionsMixin):
    """Central identity. Contains authentication data only; profile data lives in UserProfile.

    * Primary identifier: normalised E.164 phone number.
    * `password` (from AbstractBaseUser) is only used by staff/superusers for the Django admin;
      OTP-registered users get an unusable password.
    * Roles/permissions: Django's Group/Permission machinery (PermissionsMixin) so future apps
      can add permissions and groups without touching this model.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_number = models.CharField(max_length=16, unique=True, validators=[validate_e164])
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "phone_number"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        db_table = "accounts_user"
        indexes = [models.Index(fields=["-date_joined"], name="user_date_joined_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(phone_number__regex=E164_REGEX),
                name="user_phone_number_e164",
            ),
        ]

    def __str__(self) -> str:
        return self.phone_number


class UserProfile(models.Model):
    """Optional, non-authentication information about a user."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    # Informational only: not verified and not used for authentication.
    email = models.EmailField(blank=True)
    locale = models.CharField(max_length=16, default="en")
    timezone = models.CharField(max_length=64, default="UTC")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounts_userprofile"

    def __str__(self) -> str:
        return f"Profile<{self.user_id}>"
