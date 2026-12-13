from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import User


class IsAdministrator(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(
            user.is_authenticated
            and user.is_active
            and user.effective_role == User.Role.ADMINISTRATOR
        )


class IsEditorOrAdministrator(BasePermission):
    """Reusable write policy for domain endpoints introduced in later phases."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user.is_authenticated
            and user.is_active
            and user.effective_role in (User.Role.ADMINISTRATOR, User.Role.EDITOR)
        )


class IsRoleReadOnlyOrEditor(IsEditorOrAdministrator):
    def has_permission(self, request, view):
        user = request.user
        if request.method in SAFE_METHODS:
            return bool(user.is_authenticated and user.is_active)
        return super().has_permission(request, view)
