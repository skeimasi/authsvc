from django.contrib.auth.base_user import BaseUserManager
from django.db import transaction

from .phone import normalize_phone_number


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, phone_number: str, password: str | None, **extra_fields):
        phone_number = normalize_phone_number(phone_number)
        with transaction.atomic():
            user = self.model(phone_number=phone_number, **extra_fields)
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.full_clean(exclude=["password"], validate_unique=True)
            user.save(using=self._db)
        return user

    def create_user(self, phone_number: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create(phone_number, password, **extra_fields)

    def create_superuser(self, phone_number: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not password:
            raise ValueError("Superusers must have a password (used for the Django admin).")
        if not (extra_fields["is_staff"] and extra_fields["is_superuser"]):
            raise ValueError("Superuser must have is_staff=True and is_superuser=True.")
        return self._create(phone_number, password, **extra_fields)
