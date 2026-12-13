from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.library import LibraryAssetSerializer
from apps.assets.models import Asset
from apps.assets.search import LibraryPagination, library_queryset
from apps.core.access import visible_classified, visible_projects
from apps.users.permissions import IsEditorOrAdministrator
from apps.users.serializers import StrictFieldsMixin

from .access import occurrences_for, schedules_for
from .automation import dates_for, generate, resolve_link
from .models import CaptureLink, Notification, Occurrence, Project
from .workflow_api import PrivateResponseMixin
from .workflow_services import event, lock_project, require_actor


class DateRange(StrictFieldsMixin, serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()

    def validate(self, data):
        if data["start"].year < 1900:
            raise serializers.ValidationError("Calendar ranges begin in 1900 or later.")
        if (
            data["end"] < data["start"]
            or (data["end"] - data["start"]).days > 92
            or data["end"].year == 9999
        ):
            raise serializers.ValidationError("Choose an ordered range of at most 93 days.")
        return data


class CalendarView(PrivateResponseMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        bounds = DateRange(data={key: request.query_params.get(key) for key in ("start", "end")})
        bounds.is_valid(raise_exception=True)
        start, end = bounds.validated_data["start"], bounds.validated_data["end"]
        begin = timezone.make_aware(datetime.combine(start, datetime.min.time()))
        finish = timezone.make_aware(datetime.combine(end + timedelta(days=1), datetime.min.time()))
        events = []
        actual = set()
        for item in occurrences_for(request.user).filter(
            Q(starts_at__gte=begin, starts_at__lt=finish)
            | Q(deadline__gte=begin, deadline__lt=finish)
        ):
            actual.add((item.project_id, item.starts_at))
            for kind, instant in (
                ("occurrence", item.starts_at),
                ("occurrence_deadline", item.deadline),
            ):
                if instant and begin <= instant < finish:
                    events.append(
                        {
                            "id": f"{kind}-{item.pk}",
                            "kind": kind,
                            "at": instant,
                            "title": item.title,
                            "project": item.project_id,
                            "project_name": item.project.name,
                            "occurrence": item.pk,
                            "state": item.state,
                            "production_status": item.production_status,
                        }
                    )
        for project in visible_classified(
            Project.objects.filter(deadline__gte=begin, deadline__lt=finish), request.user
        ):
            events.append(
                {
                    "id": f"project-{project.pk}",
                    "kind": "project_deadline",
                    "at": project.deadline,
                    "title": project.name,
                    "project": project.pk,
                    "occurrence": None,
                }
            )
        for schedule in schedules_for(request.user).filter(enabled=True, project__status="active"):
            slots = set(
                schedule.generated_slots.filter(
                    date__gte=start - timedelta(days=1), date__lte=end + timedelta(days=1)
                ).values_list("date", flat=True)
            )
            for day, instant in dates_for(
                schedule, start - timedelta(days=1), end + timedelta(days=1)
            ):
                if (
                    begin <= instant < finish
                    and (schedule.project_id, instant) not in actual
                    and day not in slots
                ):
                    events.append(
                        {
                            "id": f"schedule-{schedule.pk}-{day}",
                            "kind": "scheduled",
                            "at": instant,
                            "title": schedule.project.name,
                            "project": schedule.project_id,
                            "occurrence": None,
                        }
                    )
        events.sort(key=lambda item: (item["at"], item["id"]))
        paginator = LibraryPagination()
        return paginator.get_paginated_response(paginator.paginate_queryset(events, request))


class ScheduleAutomationActions:
    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def generate(self, request, pk=None):
        schedule = self.get_object()
        bounds = DateRange(data=request.data)
        bounds.is_valid(raise_exception=True)
        result = generate(schedule_id=schedule.pk, actor=request.user, **bounds.validated_data)
        return Response({"created_or_adopted": result})

    def creation_defaults(self):
        return {"created_by": self.request.user}


def previous_assets(occurrence, user):
    previous = occurrence.previous_occurrence
    if previous is None or previous.deleted_at is not None:
        previous = (
            occurrences_for(user)
            .filter(project_id=occurrence.project_id, starts_at__lt=occurrence.starts_at)
            .exclude(state="skipped")
            .order_by("-starts_at", "-pk")
            .first()
        )
    if previous is None:
        return library_queryset(user).none()
    return (
        library_queryset(user)
        .filter(
            Q(occurrences=previous)
            | Q(final_for_occurrences=previous)
            | Q(versions__occurrence=previous)
            | Q(output_for_versions__occurrence=previous)
        )
        .distinct()
    )


class CarryInput(StrictFieldsMixin, serializers.Serializer):
    asset_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1),
        max_length=100,
        allow_empty=False,
    )


class OccurrenceAutomationActions:
    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def references(self, request, pk=None):
        occurrence = self.get_object()
        page = self.paginate_queryset(previous_assets(occurrence, request.user))
        return self.get_paginated_response(
            LibraryAssetSerializer(page, many=True, context=self.get_serializer_context()).data
        )

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def carry(self, request, pk=None):
        occurrence = self.get_object()
        data = CarryInput(data=request.data)
        data.is_valid(raise_exception=True)
        actor = require_actor(request.user)
        with transaction.atomic():
            project = lock_project(occurrence.project_id, actor)
            occurrence = Occurrence.objects.select_for_update().get(pk=occurrence.pk)
            assets = list(
                previous_assets(occurrence, actor).filter(pk__in=data.validated_data["asset_ids"])
            )
            if len(assets) != len(set(data.validated_data["asset_ids"])) or occurrence.state in (
                "done",
                "skipped",
            ):
                raise serializers.ValidationError(
                    "Choose available references for an open occurrence."
                )
            occurrence.assets.add(*assets)
            event(project=project, occurrence=occurrence, actor=actor, action="references_carried")
        return Response({"linked": [item.pk for item in assets]})


class NotificationSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)
    occurrence_title = serializers.CharField(
        source="occurrence.title", read_only=True, allow_null=True
    )

    class Meta:
        model = Notification
        fields = [
            "id",
            "project",
            "project_name",
            "occurrence",
            "occurrence_title",
            "kind",
            "read_at",
            "created_at",
        ]


class NotificationViewSet(PrivateResponseMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return visible_projects(
            Notification.objects.filter(user=self.request.user).select_related(
                "project", "occurrence"
            ),
            self.request.user,
        )

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        if request.data:
            raise serializers.ValidationError("No payload is required.")
        item = self.get_object()
        if not item.read_at:
            item.read_at = timezone.now()
            item.save(update_fields=["read_at", "updated_at"])
        return Response(self.get_serializer(item).data)


class CaptureSerializer(serializers.ModelSerializer):
    filename = serializers.CharField(source="asset.original_filename", read_only=True)
    title = serializers.CharField(source="occurrence.title", read_only=True)

    class Meta:
        model = CaptureLink
        fields = [
            "id",
            "occurrence",
            "asset",
            "filename",
            "title",
            "status",
            "resolved_by",
            "resolved_at",
        ]


class CaptureLinkViewSet(PrivateResponseMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = CaptureSerializer

    def get_queryset(self):
        query = visible_projects(
            CaptureLink.objects.select_related("asset", "occurrence__project"),
            self.request.user,
            "occurrence__project__",
        )
        query = query.filter(asset__in=visible_classified(Asset.objects.all(), self.request.user))
        if "occurrence" in self.request.query_params:
            value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                self.request.query_params["occurrence"]
            )
            query = query.filter(occurrence_id=value)
        return query

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def accept(self, request, pk=None):
        return self.resolve(request, True)

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def dismiss(self, request, pk=None):
        return self.resolve(request, False)

    def resolve(self, request, accept):
        if request.data:
            raise serializers.ValidationError("No payload is required.")
        item = self.get_object()
        return Response(
            self.get_serializer(
                resolve_link(link_id=item.pk, actor=request.user, accept=accept)
            ).data
        )
