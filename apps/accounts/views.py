from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.response import Response

from . import services
from .models import User
from .permissions import CanManageTargetUser, IsStaffUser
from .serializers import (
    AdminUserCreateSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
    ProfileSerializer,
)


@extend_schema(tags=["profile"])
class ProfileView(RetrieveUpdateAPIView):
    """Retrieve or update the authenticated user's profile."""

    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "put", "head", "options"]

    def get_object(self):
        return self.request.user.profile


@extend_schema_view(
    list=extend_schema(summary="List users (staff)"),
    retrieve=extend_schema(summary="Get a user (staff)"),
    create=extend_schema(summary="Create a user (staff)", request=AdminUserCreateSerializer, responses={201: AdminUserSerializer}),
    partial_update=extend_schema(summary="Update a user (staff)", request=AdminUserUpdateSerializer, responses=AdminUserSerializer),
    destroy=extend_schema(summary="Deactivate a user (staff)", responses={204: None}),
)
@extend_schema(tags=["users"])
class UserViewSet(viewsets.ModelViewSet):
    """User management for staff. DELETE deactivates the account (it does not remove data)."""

    permission_classes = [IsStaffUser, CanManageTargetUser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    search_fields = ["phone_number", "profile__first_name", "profile__last_name", "profile__email"]
    ordering_fields = ["date_joined", "phone_number"]
    ordering = ["-date_joined"]

    def get_queryset(self):
        qs = User.objects.select_related("profile")
        for flag in ("is_active", "is_staff"):
            value = self.request.query_params.get(flag)
            if value is not None:
                qs = qs.filter(**{flag: value.lower() in ("1", "true", "yes")})
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return AdminUserCreateSerializer
        if self.action == "partial_update":
            return AdminUserUpdateSerializer
        return AdminUserSerializer

    def destroy(self, request, *args, **kwargs):
        services.deactivate_user(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)
