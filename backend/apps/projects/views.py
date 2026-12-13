from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.assets.search import visible_folder_assets
from apps.core.access import visible_classified
from apps.core.api import CoreViewSet
from apps.users.models import User
from apps.users.permissions import IsEditorOrAdministrator

from .access import assignments_for, occurrences_for, schedules_for, versions_for, visitors_for
from .asset_links import AddAssetLinks
from .calendar_api import OccurrenceAutomationActions, ScheduleAutomationActions
from .models import Delivery, Project
from .serializers import (
    AssigneeSerializer,
    AssignmentSerializer,
    OccurrenceHeaderSerializer,
    OccurrenceSerializer,
    OccurrenceSummarySerializer,
    ProjectSerializer,
    ScheduleSerializer,
    VersionSerializer,
    VisitorSerializer,
)
from .workflow_api import ProjectWorkflowActions, VersionWorkflowActions


class ProjectViewSet(AddAssetLinks, ProjectWorkflowActions, CoreViewSet):
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return visible_classified(Project.objects.prefetch_related("assets"), self.request.user)

    def creation_defaults(self):
        return {"created_by": self.request.user}


class ScheduleViewSet(ScheduleAutomationActions, CoreViewSet):
    parent_filters = ("project",)
    serializer_class = ScheduleSerializer

    def get_queryset(self):
        return schedules_for(self.request.user)


class OccurrenceViewSet(AddAssetLinks, OccurrenceAutomationActions, CoreViewSet):
    parent_filters = ("project",)
    serializer_class = OccurrenceSerializer

    def wants_summary(self):
        return (
            self.action in ("list", "retrieve") and self.request.query_params.get("summary") == "1"
        )

    def get_serializer_class(self):
        if self.wants_summary():
            return (
                OccurrenceSummarySerializer if self.action == "list" else OccurrenceHeaderSerializer
            )
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = occurrences_for(self.request.user).order_by("-starts_at", "-pk")
        if self.action == "asset_counts":
            return queryset
        if self.wants_summary():
            counts = (
                visible_folder_assets(self.request.user, OuterRef("pk"))
                .order_by()
                .values("occurrences")
                .annotate(total=Count("pk"))
                .values("total")
            )
            queryset = queryset.annotate(
                asset_count=Coalesce(Subquery(counts, output_field=IntegerField()), Value(0))
            )
            if self.action == "list":
                return queryset.select_related(None)
        else:
            queryset = queryset.prefetch_related("assets")
        delivered = Delivery.objects.filter(version__occurrence=OuterRef("pk"), status="delivered")
        return queryset.annotate(has_delivery=Exists(delivered))

    @action(detail=True, methods=["get"], url_path="asset-counts")
    def asset_counts(self, request, pk=None):
        folder = self.get_object()
        return Response(
            visible_folder_assets(request.user, folder.pk).aggregate(
                total=Count("pk"),
                images=Count("pk", filter=Q(media_type="image")),
                videos=Count("pk", filter=Q(media_type="video")),
                audio=Count("pk", filter=Q(media_type="audio")),
                project_files=Count("pk", filter=Q(media_type="project_file")),
                processing=Count("pk", filter=Q(processing_status__in=("pending", "processing"))),
                failed=Count("pk", filter=Q(processing_status__in=("failed", "queue_failed"))),
                restricted=Count("pk", filter=Q(is_sensitive=True)),
            )
        )

    def creation_defaults(self):
        return {"created_by": self.request.user}


class VisitorViewSet(CoreViewSet):
    parent_filters = ("occurrence",)
    serializer_class = VisitorSerializer

    def get_queryset(self):
        return visitors_for(self.request.user)


class VersionViewSet(VersionWorkflowActions, CoreViewSet):
    parent_filters = ("project", "occurrence")
    serializer_class = VersionSerializer

    def get_queryset(self):
        return versions_for(self.request.user).prefetch_related("assets")


class AssignmentViewSet(CoreViewSet):
    parent_filters = ("project", "occurrence", "version", "user")
    serializer_class = AssignmentSerializer

    def get_queryset(self):
        return assignments_for(self.request.user)


class AssigneeViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsEditorOrAdministrator]
    serializer_class = AssigneeSerializer
    queryset = User.objects.filter(is_active=True).order_by("username", "pk")
