from django.utils.crypto import constant_time_compare
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from apps.assets.models import Asset
from apps.core.access import can_access, can_view_record, visible_classified
from apps.core.records import save_record
from apps.core.serializers import ClassifiedRelatedField, CoreSerializer
from apps.users.models import User
from apps.users.permissions import IsEditorOrAdministrator

from .access import occurrences_for, versions_for
from .asset_links import asset_links_revision
from .models import Assignment, Occurrence, Project, ProjectVersion, RecurringSchedule, Visitor
from .services import create_version, update_version


class ProjectField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        return visible_classified(Project.objects.all(), self.context["request"].user)


class OccurrenceField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        return occurrences_for(self.context["request"].user)


class VersionField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        return versions_for(self.context["request"].user)


class AssetLinksSerializer(CoreSerializer):
    assets = serializers.SerializerMethodField()
    asset_ids = ClassifiedRelatedField(
        queryset=Asset.objects.all(), source="assets", many=True, write_only=True, required=False
    )

    def get_assets(self, instance):
        return self.visible_ids(instance, "assets")

    def visible_asset(self, asset):
        return asset.pk if asset and can_view_record(asset, self.context["request"].user) else None


class AssetLinksPreconditionFailed(APIException):
    status_code = status.HTTP_412_PRECONDITION_FAILED
    default_detail = "Reload the asset links and submit their current revision in If-Match."
    default_code = "asset_links_precondition_failed"


class AssetContainerSerializer(AssetLinksSerializer):
    can_edit_assets = serializers.SerializerMethodField()
    asset_links_revision = serializers.CharField(read_only=True, default=None)

    def get_can_edit_assets(self, instance):
        request = self.context["request"]
        return IsEditorOrAdministrator().has_permission(request, None) and can_access(
            instance, request.user, "edit"
        )

    def to_representation(self, instance):
        result = super().to_representation(instance)
        if result["can_edit_assets"]:
            result["asset_links_revision"] = asset_links_revision(
                instance, self.context["request"].user, result["assets"]
            )
        return result

    def update(self, instance, validated_data):
        if "assets" not in validated_data:
            return super().update(instance, validated_data)
        request = self.context["request"]
        expected = request.headers.get("If-Match", "")

        def check_locked(record):
            current = asset_links_revision(record, request.user, self.get_assets(record))
            if not constant_time_compare(expected, current):
                raise AssetLinksPreconditionFailed()

        return save_record(
            model=self.Meta.model,
            data=validated_data,
            actor=request.user,
            instance=instance,
            check_locked=check_locked,
            preserve_hidden=True,
        )


class ProjectSerializer(AssetContainerSerializer):
    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "description",
            "project_type",
            "status",
            "production_status",
            "deadline",
            "is_sensitive",
            "created_by",
            "assets",
            "asset_ids",
            "can_edit_assets",
            "asset_links_revision",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at", "production_status"]


class ScheduleSerializer(CoreSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)
    project = ProjectField(queryset=Project.objects.none())

    def update(self, instance, validated_data):
        if instance.created_by_id is None:
            validated_data["created_by"] = self.context["request"].user
        return super().update(instance, validated_data)

    class Meta:
        model = RecurringSchedule
        fields = [
            "id",
            "project",
            "project_name",
            "frequency",
            "interval",
            "start_date",
            "end_date",
            "day_of_week",
            "day_of_month",
            "timezone",
            "enabled",
            "starts_time",
            "reminder_hours",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "created_by"]
        validators = []


class OccurrenceSerializer(AssetContainerSerializer):
    has_delivery = serializers.BooleanField(read_only=True, default=False)
    project = ProjectField(queryset=Project.objects.none())
    previous_occurrence = OccurrenceField(
        queryset=Occurrence.objects.none(), allow_null=True, required=False
    )
    final_asset = serializers.SerializerMethodField()
    final_asset_id = ClassifiedRelatedField(
        queryset=Asset.objects.all(),
        source="final_asset",
        write_only=True,
        allow_null=True,
        required=False,
    )

    class Meta:
        model = Occurrence
        fields = [
            "id",
            "project",
            "title",
            "starts_at",
            "deadline",
            "state",
            "auto_link_capture",
            "reminder_hours",
            "production_status",
            "has_delivery",
            "notes",
            "previous_occurrence",
            "final_asset",
            "final_asset_id",
            "assets",
            "asset_ids",
            "can_edit_assets",
            "asset_links_revision",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at", "production_status"]

    def get_final_asset(self, instance):
        return self.visible_asset(instance.final_asset)


class OccurrenceSummarySerializer(serializers.ModelSerializer):
    asset_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Occurrence
        fields = ["id", "project", "title", "starts_at", "asset_count"]


class OccurrenceHeaderSerializer(OccurrenceSummarySerializer):
    can_edit_assets = serializers.SerializerMethodField()
    final_asset = serializers.SerializerMethodField()
    has_delivery = serializers.BooleanField(read_only=True)
    get_can_edit_assets = AssetContainerSerializer.get_can_edit_assets

    class Meta(OccurrenceSummarySerializer.Meta):
        fields = OccurrenceSummarySerializer.Meta.fields + [
            "notes",
            "production_status",
            "state",
            "has_delivery",
            "final_asset",
            "can_edit_assets",
        ]

    def get_final_asset(self, instance):
        return (
            AssetLinksSerializer.visible_asset(self, instance.final_asset)
            if instance.final_asset_id
            else None
        )


class VisitorSerializer(CoreSerializer):
    occurrence = OccurrenceField(queryset=Occurrence.objects.none())

    class Meta:
        model = Visitor
        fields = [
            "id",
            "occurrence",
            "name",
            "rank",
            "organization",
            "classification",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class VersionSerializer(AssetLinksSerializer):
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    project = ProjectField(queryset=Project.objects.none())
    occurrence = OccurrenceField(
        queryset=Occurrence.objects.none(), allow_null=True, required=False
    )
    output_asset = serializers.SerializerMethodField()
    output_asset_id = ClassifiedRelatedField(
        queryset=Asset.objects.all(),
        source="output_asset",
        write_only=True,
        allow_null=True,
        required=False,
    )

    class Meta:
        model = ProjectVersion
        fields = [
            "id",
            "project",
            "occurrence",
            "number",
            "changelog",
            "approval_status",
            "submitted_at",
            "workflow_revision",
            "assets",
            "asset_ids",
            "output_asset",
            "output_asset_id",
            "created_by",
            "created_by_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "number",
            "created_by",
            "created_at",
            "updated_at",
            "approval_status",
            "submitted_at",
            "workflow_revision",
        ]
        validators = []

    def get_output_asset(self, instance):
        return self.visible_asset(instance.output_asset)

    def create(self, validated_data):
        return create_version(data=validated_data, actor=self.context["request"].user)

    def update(self, instance, validated_data):
        return update_version(
            instance=instance, data=validated_data, actor=self.context["request"].user
        )


class AssignmentSerializer(CoreSerializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    project = ProjectField(queryset=Project.objects.none(), allow_null=True, required=False)
    occurrence = OccurrenceField(
        queryset=Occurrence.objects.none(), allow_null=True, required=False
    )
    version = VersionField(queryset=ProjectVersion.objects.none(), allow_null=True, required=False)

    class Meta:
        model = Assignment
        fields = [
            "id",
            "user",
            "role",
            "project",
            "occurrence",
            "version",
            "due_at",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []


class AssigneeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name"]
