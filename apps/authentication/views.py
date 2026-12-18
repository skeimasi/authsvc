from django.contrib.auth import login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import services as account_services
from apps.accounts.serializers import UserSerializer

from . import services
from .serializers import (
    CSRFResponseSerializer,
    LoginResponseSerializer,
    OTPRequestResponseSerializer,
    OTPRequestSerializer,
    OTPVerifySerializer,
)

SESSION_BACKEND = "django.contrib.auth.backends.ModelBackend"


@extend_schema(tags=["auth"], responses=CSRFResponseSerializer, summary="Get a CSRF token (sets the CSRF cookie)")
@method_decorator(ensure_csrf_cookie, name="dispatch")
class CSRFView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrf_token": get_token(request._request)})


@extend_schema(
    tags=["auth"],
    request=OTPRequestSerializer,
    responses={202: OTPRequestResponseSerializer},
    summary="Request a one-time code by SMS",
    description=(
        "Always answers 202 for any valid number, whether or not an account exists "
        "(no user enumeration). 429 when the resend cooldown or hourly limit applies."
    ),
)
class OTPRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issued = services.request_otp(serializer.validated_data["phone_number"], ip=_client_ip(request))
        return Response(
            {
                "detail": "If the number is valid, a verification code has been sent.",
                "expires_in": issued.expires_in,
                "resend_in": issued.resend_in,
            },
            status=status.HTTP_202_ACCEPTED,
        )


@extend_schema(
    tags=["auth"],
    request=OTPVerifySerializer,
    responses={200: LoginResponseSerializer, 201: LoginResponseSerializer},
    summary="Verify the code: logs in (or registers and logs in)",
    description="Starts a new session (cookie `sessionid`, HttpOnly). 201 when a new account was created.",
)
class OTPVerifyView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, created = services.verify_otp(
            serializer.validated_data["phone_number"], serializer.validated_data["code"]
        )
        # Rotates the session key (prevents fixation) and the CSRF token.
        login(request._request, user, backend=SESSION_BACKEND)
        body = {
            "user": UserSerializer(user).data,
            "created": created,
            "csrf_token": get_token(request._request),
        }
        return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@extend_schema(tags=["auth"], request=None, responses={204: None}, summary="Log out (destroys the session)")
class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["auth"])
class MeView(APIView):
    """The currently authenticated user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserSerializer, summary="Current user")
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(responses={204: None}, summary="Deactivate my own account and log out")
    def delete(self, request):
        account_services.deactivate_user(request.user)
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _client_ip(request) -> str | None:
    # DRF resolves X-Forwarded-For using NUM_PROXIES; reuse its logic for consistency.
    from rest_framework.throttling import BaseThrottle

    return BaseThrottle().get_ident(request) or None
