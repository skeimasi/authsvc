"""Business operations on users. Views stay thin and call these."""

from django.db import transaction

from .models import User


def create_user(*, phone_number: str, is_active: bool = True, is_staff: bool = False, profile: dict | None = None) -> User:
    with transaction.atomic():
        user = User.objects.create_user(phone_number, is_active=is_active, is_staff=is_staff)
        if profile:
            update_profile(user, profile)
    return user


def update_profile(user: User, data: dict) -> None:
    profile = user.profile
    for field, value in data.items():
        setattr(profile, field, value)
    profile.save()


def update_user(user: User, *, is_active=None, is_staff=None, profile: dict | None = None) -> User:
    with transaction.atomic():
        fields = []
        if is_active is not None:
            user.is_active = is_active
            fields.append("is_active")
        if is_staff is not None:
            user.is_staff = is_staff
            fields.append("is_staff")
        if fields:
            user.save(update_fields=fields)
        if profile:
            update_profile(user, profile)
    return user


def deactivate_user(user: User) -> None:
    """Accounts are deactivated, not deleted: keeps referential integrity for future apps.

    Django's ModelBackend refuses inactive users, so existing sessions stop working at once.
    """
    if user.is_active:
        user.is_active = False
        user.save(update_fields=["is_active"])

