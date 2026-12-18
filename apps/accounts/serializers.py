import re
from zoneinfo import available_timezones

from django.db import IntegrityError
from rest_framework import serializers

from . import services
from .fields import PhoneNumberField
from .models import User, UserProfile

_LOCALE = re.compile(r"^[a-z]{2,3}([-_][A-Za-z0-9]{2,8})*$")


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = ("first_name", "last_name", "email", "locale", "timezone", "updated_at")
        read_only_fields = ("updated_at",)

    def validate_timezone(self, value: str) -> str:
        if value not in available_timezones():
            raise serializers.ValidationError("Unknown timezone (use an IANA name such as 'Europe/Amsterdam').")
        return value

    def validate_locale(self, value: str) -> str:
        if not _LOCALE.match(value):
            raise serializers.ValidationError("Invalid locale (e.g. 'en', 'nl-NL').")
        return value


class UserSerializer(serializers.ModelSerializer):
    """What a user may see about themselves."""

    profile = ProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = ("id", "phone_number", "is_active", "is_staff", "date_joined", "last_login", "profile")
        read_only_fields = fields


class AdminUserSerializer(UserSerializer):
    """What staff see when managing users."""

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ("is_superuser",)
        read_only_fields = fields


class _AdminWriteBase(serializers.ModelSerializer):
    profile = ProfileSerializer(required=False)

    def validate_is_staff(self, value: bool) -> bool:
        current = self.instance.is_staff if self.instance else False
        if value != current and not self.context["request"].user.is_superuser:
            raise serializers.ValidationError("Only superusers can change staff status.")
        return value

    def to_representation(self, instance):
        return AdminUserSerializer(instance, context=self.context).data


class AdminUserCreateSerializer(_AdminWriteBase):
    phone_number = PhoneNumberField()

    class Meta:
        model = User
        fields = ("phone_number", "is_active", "is_staff", "profile")

    def validate_phone_number(self, value: str) -> str:
        if User.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("A user with this phone number already exists.")
        return value

    def create(self, validated_data):
        try:
            return services.create_user(**validated_data)
        except IntegrityError:  # concurrent duplicate
            raise serializers.ValidationError(
                {"phone_number": ["A user with this phone number already exists."]}
            ) from None


class AdminUserUpdateSerializer(_AdminWriteBase):
    """The phone number is the identity and cannot be changed through the API."""

    class Meta:
        model = User
        fields = ("is_active", "is_staff", "profile")

    def update(self, instance, validated_data):
        return services.update_user(instance, **validated_data)
