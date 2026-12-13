from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class UserInspectionAdmin(UserAdmin):
    """Inspect accounts; all mutations use guarded API services and the Vue UI."""

    list_display = ["username", "email", "role", "is_active"]
    list_filter = ["role", "is_active"]
    fieldsets = UserAdmin.fieldsets + (("MAMS", {"fields": ("role",)}),)
    readonly_fields = [field.name for field in User._meta.fields] + ["groups", "user_permissions"]

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.effective_role == User.Role.ADMINISTRATOR

    def has_add_permission(self, request):
        return False

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
