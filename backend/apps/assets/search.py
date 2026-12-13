"""Permission-scoped library queries. Never search invisible relationship metadata."""

from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination

from apps.core.access import visible_classified
from apps.projects.models import Project

from .models import Asset, Category, Tag


class LibraryPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        if getattr(view, "asset_occurrence", None) is not None:
            self.page_size = 24
        return super().paginate_queryset(queryset, request, view)


class SearchParameters(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    filename = serializers.CharField(max_length=255, required=False, allow_blank=True)
    tag = serializers.CharField(max_length=100, required=False, allow_blank=True)
    category = serializers.CharField(max_length=100, required=False, allow_blank=True)
    tag_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    category_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    project = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    project_type = serializers.ChoiceField(choices=Project.Type.values, required=False)
    media_type = serializers.ChoiceField(choices=Asset.MediaType.values, required=False)
    uploader = serializers.CharField(max_length=150, required=False, allow_blank=True)
    uploaded_by = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    date_field = serializers.ChoiceField(
        choices=["created_at", "uploaded_at", "capture_date"], default="created_at"
    )
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=["newest", "oldest", "filename", "relevance"], default="newest"
    )
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)

    def validate(self, attrs):
        if attrs.get("date_from") and attrs.get("date_to"):
            if attrs["date_from"] > attrs["date_to"]:
                raise serializers.ValidationError({"date_to": "End date must follow start date."})
        if attrs.get("date_to") and attrs["date_to"].year == 9999:
            raise serializers.ValidationError({"date_to": "End date is outside supported range."})
        return attrs


def library_queryset(user):
    return (
        visible_classified(Asset.objects.all(), user)
        .select_related("uploaded_by")
        .prefetch_related(
            Prefetch("categories", queryset=visible_classified(Category.objects.all(), user)),
            Prefetch("tags", queryset=visible_classified(Tag.objects.all(), user)),
        )
    )


def visible_folder_assets(user, occurrence_id):
    return visible_classified(Asset.objects.filter(occurrences=occurrence_id), user)


def project_links(projects, asset_id):
    """All five supported association paths, scoped before their use in search."""
    condition = Q()
    for path in (
        "projects",
        "occurrences__project",
        "versions__project",
        "final_for_occurrences__project",
        "output_for_versions__project",
    ):
        filters = {f"{path}__pk": OuterRef("pk")}
        if path != "projects":
            parent = path.split("__")[0]
            filters[f"{parent}__deleted_at__isnull"] = True
            if parent in ("versions", "output_for_versions"):
                filters[f"{parent}__occurrence__deleted_at__isnull"] = True
        condition |= Q(Exists(Asset.objects.filter(pk=asset_id, **filters)))
    return projects.filter(condition)


def in_projects(queryset, projects):
    # Independent correlated EXISTS prevent row multiplication across M2M paths.
    paths = [
        "assets",
        "occurrences__assets",
        "versions__assets",
        "occurrences__final_asset",
        "versions__output_asset",
    ]
    condition = Q()
    for path in paths:
        filters = {f"{path}__pk": OuterRef("pk")}
        if path != "assets":
            parent = path.split("__")[0]
            filters[f"{parent}__deleted_at__isnull"] = True
            if parent == "versions":
                filters["versions__occurrence__deleted_at__isnull"] = True
        condition |= Q(Exists(projects.filter(**filters)))
    return queryset.filter(condition)


def text_match(queryset, fields, text):
    query = SearchQuery(text, config="simple", search_type="websearch")
    condition = Q(_text=query)
    for field in fields:
        condition |= Q(**{f"{field}__icontains": text})
    return queryset.alias(_text=SearchVector(*fields, config="simple")).filter(condition)


def search_assets(queryset, params, user):
    validator = SearchParameters(data=params)
    validator.is_valid(raise_exception=True)
    values = validator.validated_data
    for field in ("media_type", "uploaded_by"):
        if field in values:
            queryset = queryset.filter(**{field: values[field]})
    if values.get("filename"):
        queryset = queryset.filter(original_filename__icontains=values["filename"])
    if values.get("uploader"):
        text = values["uploader"]
        queryset = queryset.filter(
            Q(uploaded_by__username__icontains=text)
            | Q(uploaded_by__first_name__icontains=text)
            | Q(uploaded_by__last_name__icontains=text)
        )
    for name, model in (("tag", Tag), ("category", Category)):
        labels = visible_classified(model.objects.all(), user)
        if values.get(name):
            labels = labels.filter(name__icontains=values[name])
        if values.get(f"{name}_id"):
            labels = labels.filter(pk=values[f"{name}_id"])
        if values.get(name) or values.get(f"{name}_id"):
            queryset = queryset.filter(Exists(labels.filter(assets__pk=OuterRef("pk"))))
    if values.get("project") or values.get("project_type"):
        projects = visible_classified(Project.objects.all(), user)
        if values.get("project"):
            projects = projects.filter(pk=values["project"])
        if values.get("project_type"):
            projects = projects.filter(project_type=values["project_type"])
        queryset = in_projects(queryset, projects)
    for key, operator in (("date_from", "gte"), ("date_to", "lt")):
        if key in values:
            day = values[key] + (timedelta(days=1) if key == "date_to" else timedelta())
            boundary = timezone.make_aware(datetime.combine(day, time.min))
            queryset = queryset.filter(**{f"{values['date_field']}__{operator}": boundary})
    if values.get("q"):
        text = values["q"]
        query = SearchQuery(text, config="simple", search_type="websearch")
        vector = SearchVector("original_filename", "notes", config="simple")
        tags = text_match(visible_classified(Tag.objects.all(), user), ["name"], text)
        categories = text_match(visible_classified(Category.objects.all(), user), ["name"], text)
        uploaders = text_match(
            get_user_model().objects.all(), ["username", "first_name", "last_name"], text
        )
        queryset = queryset.alias(search_document=vector).annotate(
            search_rank=SearchRank(vector, query)
        )
        queryset = queryset.filter(
            Q(search_document=query)
            | Q(original_filename__icontains=text)
            | Q(Exists(uploaders.filter(pk=OuterRef("uploaded_by_id"))))
            | Q(Exists(tags.filter(assets__pk=OuterRef("pk"))))
            | Q(Exists(categories.filter(assets__pk=OuterRef("pk"))))
        )
    order = values["ordering"]
    ordering = {
        "newest": ["-created_at", "-pk"],
        "oldest": ["created_at", "pk"],
        "filename": ["original_filename", "pk"],
        "relevance": ["-search_rank", "-pk"] if values.get("q") else ["-created_at", "-pk"],
    }
    return queryset.order_by(*ordering[order])
