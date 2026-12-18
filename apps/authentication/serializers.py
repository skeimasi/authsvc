from django.conf import settings
from rest_framework import serializers

from apps.accounts.fields import PhoneNumberField
from apps.accounts.serializers import UserSerializer


class OTPRequestSerializer(serializers.Serializer):
    phone_number = PhoneNumberField()


class OTPRequestResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()
    expires_in = serializers.IntegerField(help_text="Seconds until the code expires.")
    resend_in = serializers.IntegerField(help_text="Seconds until a new code may be requested.")


class OTPVerifySerializer(serializers.Serializer):
    phone_number = PhoneNumberField()
    code = serializers.RegexField(r"^\d+$", min_length=4, max_length=10, trim_whitespace=True)

    def validate_code(self, value: str) -> str:
        if len(value) != settings.OTP_LENGTH:
            raise serializers.ValidationError("The code is invalid or has expired.")
        return value


class LoginResponseSerializer(serializers.Serializer):
    user = UserSerializer()
    created = serializers.BooleanField(help_text="True when this verification registered a new account.")
    csrf_token = serializers.CharField(help_text="Fresh CSRF token; send as X-CSRFToken. The token rotates on login.")


class CSRFResponseSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()
