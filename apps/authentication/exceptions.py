from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidOTP(APIException):
    """Deliberately generic: wrong, expired, burned or non-existent codes look identical."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The code is invalid or has expired."
    default_code = "invalid_code"


class AccountDisabled(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "This account is disabled."
    default_code = "account_disabled"


class SMSUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The verification code could not be sent. Please try again shortly."
    default_code = "sms_unavailable"
