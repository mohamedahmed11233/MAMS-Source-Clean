from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.assets.library import LibraryAssetSerializer
from apps.assets.search import library_queryset
from apps.core.access import visible_projects
from apps.users.permissions import IsAdministrator, IsEditorOrAdministrator, IsRoleReadOnlyOrEditor
from apps.users.serializers import StrictFieldsMixin

from .access import versions_for
from .models import Delivery, ProductionStatus, ProjectVersion, VersionReview, WorkflowActivity
from .serializers import VersionField, VersionSerializer
from .workflow_services import (
    change_production,
    create_delivery,
    finish_delivery,
    review_version,
    scope_occurrence,
    submit_version,
)


class RevisionInput(StrictFieldsMixin, serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=0, max_value=2**31 - 1)


class ReviewInput(RevisionInput):
    status = serializers.ChoiceField(choices=ProjectVersion.ApprovalStatus.values)
    comment = serializers.CharField(max_length=10000, allow_blank=True, default="")


class ProductionInput(StrictFieldsMixin, serializers.Serializer):
    status = serializers.ChoiceField(choices=ProductionStatus.values)
    expected_status = serializers.ChoiceField(choices=ProductionStatus.values)
    occurrence = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False, allow_null=True
    )


class ReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(source="reviewer.username", read_only=True)

    class Meta:
        model = VersionReview
        fields = [
            "id",
            "version",
            "reviewer",
            "reviewer_username",
            "status",
            "comment",
            "reviewed_at",
            "revision",
        ]


class DeliverySerializer(StrictFieldsMixin, serializers.ModelSerializer):
    version = VersionField(queryset=ProjectVersion.objects.none())
    project = serializers.IntegerField(source="version.project_id", read_only=True)
    occurrence = serializers.IntegerField(
        source="version.occurrence_id", read_only=True, allow_null=True
    )
    version_number = serializers.IntegerField(source="version.number", read_only=True)

    class Meta:
        model = Delivery
        fields = [
            "id",
            "version",
            "project",
            "occurrence",
            "version_number",
            "approval",
            "recipient",
            "kind",
            "status",
            "notes",
            "created_by",
            "completed_by",
            "delivered_at",
            "workflow_revision",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "approval",
            "status",
            "created_by",
            "completed_by",
            "delivered_at",
            "workflow_revision",
            "created_at",
        ]

    def create(self, validated_data):
        return create_delivery(data=validated_data, actor=self.context["request"].user)


class ActivitySerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = WorkflowActivity
        fields = [
            "id",
            "project",
            "occurrence",
            "version",
            "actor",
            "actor_username",
            "action",
            "details",
            "created_at",
        ]


def input_data(serializer, request):
    instance = serializer(data=request.data)
    instance.is_valid(raise_exception=True)
    return instance.validated_data


class PrivateResponseMixin:
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class ProjectWorkflowActions(PrivateResponseMixin):
    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def workflow(self, request, pk=None):
        project = self.get_object()
        occurrence_id = request.query_params.get("occurrence")
        if occurrence_id:
            occurrence_id = serializers.IntegerField(
                min_value=1, max_value=2**63 - 1
            ).run_validation(occurrence_id)
        occurrence = scope_occurrence(project, occurrence_id)
        versions = (
            versions_for(request.user)
            .filter(project=project, occurrence=occurrence)
            .prefetch_related("assets")
        )
        uploaded = (
            versions.exclude(output_asset__storage_key="")
            .filter(output_asset__isnull=False)
            .order_by("-created_at", "-pk")
            .first()
        )
        approved = (
            versions.filter(approval_status="approved").order_by("-created_at", "-pk").first()
        )
        presentation = (
            Delivery.objects.filter(
                version__project=project,
                version__occurrence=occurrence,
                kind="internal_presentation",
                status="delivered",
            )
            .order_by("-delivered_at", "-pk")
            .first()
        )

        def reference(version):
            return (
                VersionSerializer(version, context=self.get_serializer_context()).data
                if version
                else None
            )

        presented = versions.filter(pk=presentation.version_id).first() if presentation else None
        return Response(
            {
                "project": project.pk,
                "occurrence": occurrence.pk if occurrence else None,
                "production_status": (occurrence or project).production_status,
                "latest_uploaded_version": reference(uploaded),
                "latest_approved_version": reference(approved),
                "presented_version": reference(presented),
                "presentation": DeliverySerializer(
                    presentation, context=self.get_serializer_context()
                ).data
                if presentation
                else None,
            }
        )

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def production(self, request, pk=None):
        project = self.get_object()
        data = input_data(ProductionInput, request)
        target = change_production(
            project_id=project.pk,
            actor=request.user,
            occurrence_id=data.pop("occurrence", None),
            **data,
        )
        return Response({"production_status": target.production_status})


class VersionWorkflowActions(PrivateResponseMixin):
    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def submit(self, request, pk=None):
        version = self.get_object()
        result = submit_version(
            version_id=version.pk, actor=request.user, **input_data(RevisionInput, request)
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdministrator])
    def review(self, request, pk=None):
        version = self.get_object()
        result = review_version(
            version_id=version.pk, actor=request.user, **input_data(ReviewInput, request)
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def reviews(self, request, pk=None):
        version = self.get_object()
        page = self.paginate_queryset(version.reviews.select_related("reviewer").all())
        return self.get_paginated_response(ReviewSerializer(page, many=True).data)

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def compare(self, request, pk=None):
        left = self.get_object()
        other = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
            request.query_params.get("other")
        )
        right = versions_for(request.user).filter(pk=other).prefetch_related("assets").first()
        if (
            not right
            or right.project_id != left.project_id
            or right.occurrence_id != left.occurrence_id
        ):
            raise serializers.ValidationError(
                {"other": "Choose a visible version in the same project/occurrence."}
            )
        outputs = {
            item.pk: item
            for item in library_queryset(request.user).filter(
                pk__in=[value for value in (left.output_asset_id, right.output_asset_id) if value]
            )
        }

        def side(version):
            output = outputs.get(version.output_asset_id)
            return {
                "version": self.get_serializer(version).data,
                "output": LibraryAssetSerializer(output, context=self.get_serializer_context()).data
                if output
                else None,
            }

        left_ids = set(self.get_serializer(left).data["assets"])
        right_ids = set(self.get_serializer(right).data["assets"])
        a, b = outputs.get(left.output_asset_id), outputs.get(right.output_asset_id)
        identical = (
            bool(a.checksum == b.checksum)
            if a
            and b
            and a.checksum
            and b.checksum
            and a.integrity_status != "invalid"
            and b.integrity_status != "invalid"
            else None
        )
        return Response(
            {
                "left": side(left),
                "right": side(right),
                "added_asset_ids": sorted(right_ids - left_ids),
                "removed_asset_ids": sorted(left_ids - right_ids),
                "byte_identical": identical,
            }
        )


class DeliveryViewSet(PrivateResponseMixin, viewsets.ModelViewSet):
    serializer_class = DeliverySerializer
    permission_classes = [IsRoleReadOnlyOrEditor]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = visible_projects(
            Delivery.objects.select_related("version__project", "approval"),
            self.request.user,
            "version__project__",
        )
        for key in ("project", "occurrence", "version"):
            if key in self.request.query_params:
                value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                    self.request.query_params[key]
                )
                field = key if key == "version" else f"version__{key}"
                queryset = queryset.filter(**{f"{field}_id": value})
        return queryset

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def complete(self, request, pk=None):
        return self.finish(request, "delivered")

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def cancel(self, request, pk=None):
        return self.finish(request, "cancelled")

    def finish(self, request, status):
        delivery = self.get_object()
        result = finish_delivery(
            delivery_id=delivery.pk,
            actor=request.user,
            status=status,
            **input_data(RevisionInput, request),
        )
        return Response(self.get_serializer(result).data)


class WorkflowActivityViewSet(PrivateResponseMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ActivitySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = visible_projects(
            WorkflowActivity.objects.select_related("actor", "project"), self.request.user
        )
        for key in ("project", "occurrence", "version"):
            if key in self.request.query_params:
                value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                    self.request.query_params[key]
                )
                queryset = queryset.filter(**{f"{key}_id": value})
        return queryset
