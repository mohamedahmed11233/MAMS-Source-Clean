from django.conf import settings
from rest_framework import serializers

from apps.core.access import can_view_record, is_administrator
from apps.core.serializers import ClassifiedRelatedField
from apps.users.serializers import StrictFieldsMixin

from .media import file_kind
from .models import Category, ImportJob, Tag, UploadSession


class UploadOptionsSerializer(StrictFieldsMixin, serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, max_length=10000)
    is_sensitive = serializers.BooleanField(required=False, default=False)
    capture_date = serializers.DateTimeField(required=False, allow_null=True)
    tag_ids = ClassifiedRelatedField(
        queryset=Tag.objects.all(), source="tags", many=True, required=False
    )
    category_ids = ClassifiedRelatedField(
        queryset=Category.objects.all(), source="categories", many=True, required=False
    )

    def validate_is_sensitive(self, value):
        if value and not is_administrator(self.context["request"].user):
            raise serializers.ValidationError(
                "Only administrators may classify restricted uploads."
            )
        return value


class SingleUploadSerializer(UploadOptionsSerializer):
    file = serializers.FileField()


class BulkUploadSerializer(UploadOptionsSerializer):
    files = serializers.ListField(child=serializers.FileField(), allow_empty=False)

    def validate_files(self, files):
        if (
            len(files) > settings.MEDIA_MAX_BULK_FILES
            or sum(item.size for item in files) > settings.MEDIA_MAX_BULK_BYTES
        ):
            raise serializers.ValidationError("Batch limit exceeded.")
        return files


class CreateUploadSerializer(UploadOptionsSerializer):
    filename = serializers.CharField(max_length=255)
    size = serializers.IntegerField(min_value=1)

    def validate_filename(self, value):
        file_kind(value)
        return value


def options_json(options):
    result = {}
    for key, value in options.items():
        if key in ("tags", "categories"):
            result["tag_ids" if key == "tags" else "category_ids"] = [item.pk for item in value]
        elif key == "capture_date":
            result[key] = value.isoformat() if value else None
        else:
            result[key] = value
    return result


class UploadSessionSerializer(serializers.ModelSerializer):
    asset_id = serializers.SerializerMethodField()

    class Meta:
        model = UploadSession
        fields = [
            "id",
            "filename",
            "expected_size",
            "offset",
            "state",
            "expires_at",
            "asset_id",
            "duplicate",
        ]

    def get_asset_id(self, session):
        if session.asset and (can_view_record(session.asset, self.context["request"].user)):
            return session.asset_id
        return None


class ImportCreateSerializer(StrictFieldsMixin, serializers.Serializer):
    root_alias = serializers.CharField(max_length=100)
    subdirectory = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=500
    )
    is_sensitive = serializers.BooleanField(default=True)

    def validate(self, data):
        from .importing import import_directory

        import_directory(data["root_alias"], data["subdirectory"])
        return data


class ImportJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportJob
        fields = [
            "id",
            "root_alias",
            "subdirectory",
            "is_sensitive",
            "state",
            "scanned",
            "imported",
            "duplicates",
            "errors",
            "skipped",
            "error_code",
            "created_at",
            "completed_at",
        ]
