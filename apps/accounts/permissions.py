from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsStaffUser(BasePermission):
    """Active staff members only."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.is_staff)


class CanManageTargetUser(BasePermission):
    """Staff may manage ordinary users; only superusers may modify staff/superuser accounts."""

    def has_object_permission(self, request, view, obj) -> bool:
        if request.user.is_superuser:
            return True
        if request.method in SAFE_METHODS:
            return True
        return not (obj.is_staff or obj.is_superuser)
