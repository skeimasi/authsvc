import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import User, UserProfile
from apps.accounts.phone import normalize_phone_number


class TestPhoneNormalization:
    @pytest.mark.parametrize(
        "raw",
        ["+31612345678", "+31 6 1234 5678", "+31-6-12345678", "  +31612345678  ", "+31 (0)6 12345678"],
    )
    def test_formats_normalise_to_e164(self, raw):
        assert normalize_phone_number(raw) == "+31612345678"

    @pytest.mark.parametrize("raw", ["", "abc", "12345", "+1", "+999999999999", "0612345678", None])
    def test_invalid_numbers_rejected(self, raw):
        with pytest.raises(ValidationError):
            normalize_phone_number(raw)

    def test_default_region_allows_national_format(self, settings):
        settings.DEFAULT_PHONE_REGION = "NL"
        assert normalize_phone_number("06 12345678") == "+31612345678"


class TestUserCreation:
    def test_create_user_normalises_and_sets_unusable_password(self, db):
        user = User.objects.create_user("+31 6 1234 5678")
        assert user.phone_number == "+31612345678"
        assert not user.has_usable_password()
        assert user.is_active and not user.is_staff and not user.is_superuser
        assert str(user.pk)  # UUID primary key

    def test_profile_created_automatically(self, user):
        assert isinstance(user.profile, UserProfile)
        assert user.profile.locale == "en" and user.profile.timezone == "UTC"

    def test_phone_is_login_identifier(self):
        assert User.USERNAME_FIELD == "phone_number"

    def test_duplicate_phone_rejected_after_normalisation(self, user):
        with pytest.raises(ValidationError):
            User.objects.create_user("+31 6 1234 5678")

    def test_superuser_requires_password(self, db):
        with pytest.raises(ValueError):
            User.objects.create_superuser("+31622222222")

    def test_superuser_flags_and_password_login(self, superuser):
        assert superuser.is_staff and superuser.is_superuser and superuser.check_password(
            "a-very-long-test-password-1"
        )

    def test_invalid_phone_rejected_by_manager(self, db):
        with pytest.raises(ValidationError):
            User.objects.create_user("not-a-phone")


class TestDatabaseConstraints:
    def test_unique_constraint_enforced_by_database(self, user):
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.bulk_create([User(phone_number=user.phone_number)])

    @pytest.mark.parametrize("bad", ["0612345678", "+0612345678", "+31 612345678", "abc", "+1234"])
    def test_check_constraint_blocks_non_e164_even_bypassing_validation(self, db, bad):
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.bulk_create([User(phone_number=bad)])

    def test_profile_is_one_to_one(self, user):
        with pytest.raises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(user=user)

    def test_deleting_user_cascades_to_profile(self, user):
        pk = user.pk
        user.delete()
        assert not UserProfile.objects.filter(user_id=pk).exists()
