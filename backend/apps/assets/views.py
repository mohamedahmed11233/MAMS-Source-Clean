from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from apps.core.access import visible_classified
from apps.core.api import CoreViewSet
from apps.projects.access import occurrences_for
from apps.users.permissions import IsAdministrator

from .library import LibraryActions
from .media_views import MediaAssetActions
from .models import Category, Tag
from .search import library_queryset, search_assets, visible_folder_assets
from .serializers import AssetSerializer, CategorySerializer, TagSerializer


class TaxonomyViewSet(CoreViewSet):
    def get_permissions(self):
        classes = [IsAuthenticated] if self.request.method in SAFE_METHODS else [IsAdministrator]
        return [permission() for permission in classes]

    def get_queryset(self):
        return visible_classified(self.queryset.all(), self.request.user)


class CategoryViewSet(TaxonomyViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer


class TagViewSet(TaxonomyViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer


class AssetViewSet(LibraryActions, MediaAssetActions, CoreViewSet):
    serializer_class = AssetSerializer

    def get_queryset(self):
        queryset = library_queryset(self.request.user)
        if self.action in ("download", "thumbnail", "preview"):
            queryset = visible_classified(
                queryset, self.request.user, "download" if self.action == "download" else "preview"
            )
        if self.action != "list":
            return queryset
        params = self.request.query_params
        if "occurrence" in params:
            identifier = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
            folder_id = identifier.run_validation(params["occurrence"])
            folders = occurrences_for(self.request.user)
            params = params.copy()
            if "project" in params:
                folders = folders.filter(project_id=identifier.run_validation(params["project"]))
                params.pop("project")
            self.asset_occurrence = get_object_or_404(
                folders.select_related(None).only("pk", "project_id"), pk=folder_id
            )
            queryset = queryset.filter(pk__in=visible_folder_assets(self.request.user, folder_id))
        return search_assets(queryset, params, self.request.user)

    def creation_defaults(self):
        return {"uploaded_by": self.request.user}
