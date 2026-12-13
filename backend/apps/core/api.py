from rest_framework import serializers, viewsets
from rest_framework.exceptions import NotFound

from apps.core.access import active_ancestors, can_access
from apps.users.permissions import IsRoleReadOnlyOrEditor


class CoreViewSet(viewsets.ModelViewSet):
    parent_filters = ()
    permission_classes = [IsRoleReadOnlyOrEditor]
    # Destructive deletion awaits the recycle/retention service in Phase 8.
    http_method_names = ["get", "post", "patch", "put", "delete", "head", "options"]

    def get_object(self):
        item = super().get_object()
        if not can_access(
            item,
            self.request.user,
            "view" if self.request.method in ("GET", "HEAD", "OPTIONS") else "edit",
        ):
            raise NotFound()
        return item

    def perform_destroy(self, instance):
        from apps.security.recycle import trash

        trash(instance, self.request.user)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["creation_defaults"] = self.creation_defaults()
        return context

    def creation_defaults(self):
        return {}

    def filter_queryset(self, queryset):
        queryset = active_ancestors(super().filter_queryset(queryset))
        for name in self.parent_filters:
            if name in self.request.query_params:
                value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                    self.request.query_params[name]
                )
                queryset = queryset.filter(**{name + "_id": value})
        return queryset
