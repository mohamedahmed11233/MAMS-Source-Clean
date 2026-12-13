from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.access import is_administrator, visible_classified
from apps.projects.access import occurrences_for, versions_for
from apps.projects.models import Project

from .models import Asset, Category, Tag
from .search import (
    LibraryPagination,
    SearchParameters,
    in_projects,
    library_queryset,
    project_links,
    search_assets,
)
from .serializers import AssetSerializer


class LibraryAssetSerializer(AssetSerializer):
    category_labels = serializers.SerializerMethodField()
    tag_labels = serializers.SerializerMethodField()
    uploader = serializers.SerializerMethodField()
    preview_mime = serializers.CharField(read_only=True)

    class Meta(AssetSerializer.Meta):
        fields = AssetSerializer.Meta.fields + [
            "category_labels",
            "tag_labels",
            "uploader",
            "preview_mime",
        ]

    def get_category_labels(self, asset):
        return [{"id": item.pk, "name": item.name} for item in asset.categories.all()]

    def get_tag_labels(self, asset):
        return [{"id": item.pk, "name": item.name} for item in asset.tags.all()]

    def get_uploader(self, asset):
        return {"id": asset.uploaded_by_id, "username": asset.uploaded_by.username}


class LibraryActions:
    pagination_class = LibraryPagination

    def get_serializer_class(self):
        return (
            LibraryAssetSerializer
            if self.action in ("list", "retrieve", "related")
            else AssetSerializer
        )

    def retrieve(self, request, *args, **kwargs):
        asset = self.get_object()
        response = self.get_serializer(asset).data
        if is_administrator(request.user):
            response["source_paths"] = list(
                asset.source_paths.order_by("root_alias", "relative_path").values(
                    "root_alias", "relative_path"
                )
            )
        # Details expose only contexts whose parent project is visible.
        projects = project_links(visible_classified(Project.objects.all(), request.user), asset.pk)
        response["projects"] = list(projects.values("id", "name", "project_type"))
        response["occurrences"] = list(
            occurrences_for(request.user)
            .filter(Q(assets=asset) | Q(final_asset=asset))
            .distinct()
            .values("id", "title", "project_id")
        )
        response["versions"] = list(
            versions_for(request.user)
            .filter(Q(assets=asset) | Q(output_asset=asset))
            .distinct()
            .values("id", "number", "project_id", "occurrence_id")
        )
        return Response(response)

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def related(self, request, pk=None):
        asset = self.get_object()
        projects = project_links(visible_classified(Project.objects.all(), request.user), asset.pk)
        candidates = library_queryset(request.user).exclude(pk=asset.pk)
        project_assets = in_projects(Asset.objects.all(), projects).values("pk")
        tags = visible_classified(Tag.objects.filter(assets=asset), request.user)
        categories = visible_classified(Category.objects.filter(assets=asset), request.user)
        candidates = candidates.filter(
            Q(pk__in=project_assets)
            | Q(Exists(tags.filter(assets__pk=OuterRef("pk"))))
            | Q(Exists(categories.filter(assets__pk=OuterRef("pk"))))
        )
        candidates = search_assets(candidates, request.query_params, request.user)
        page = self.paginate_queryset(candidates)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class LibraryOptionsView(APIView):
    """Paginated autocomplete; no unbounded dictionaries or hidden label discovery."""

    permission_classes = [IsAuthenticated]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get(self, request):
        kind = request.query_params.get("kind", "category")
        text = request.query_params.get("q", "").strip()
        if len(text) > 200:
            raise serializers.ValidationError({"q": "Use at most 200 characters."})
        assets = visible_classified(Asset.objects.all(), request.user)
        if kind in ("category", "tag"):
            model = Category if kind == "category" else Tag
            records = visible_classified(model.objects.all(), request.user).filter(
                name__icontains=text
            )
            relation = "tags" if kind == "tag" else "categories"
            records = records.filter(Exists(assets.filter(**{f"{relation}__pk": OuterRef("pk")})))
            records = records.order_by("name", "pk").values("id", "name")
        elif kind == "project":
            records = visible_classified(Project.objects.all(), request.user).filter(
                name__icontains=text
            )
            records = records.order_by("name", "pk").values("id", "name", "project_type")
        elif kind == "uploader":
            records = (
                get_user_model()
                .objects.filter(username__icontains=text)
                .filter(Exists(assets.filter(uploaded_by_id=OuterRef("pk"))))
                .order_by("username", "pk")
                .values("id", "username")
            )
        else:
            raise serializers.ValidationError(
                {"kind": "Choose category, tag, project or uploader."}
            )
        # Validate page_size consistently with the library.
        validator = SearchParameters(data=request.query_params)
        validator.is_valid(raise_exception=True)
        paginator = LibraryPagination()
        page = paginator.paginate_queryset(records, request)
        return paginator.get_paginated_response(list(page))
