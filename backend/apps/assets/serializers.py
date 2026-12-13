from rest_framework import serializers

from apps.core.access import can_access
from apps.core.serializers import ClassifiedRelatedField, CoreSerializer

from .models import Asset, Category, Tag


class CategorySerializer(CoreSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "description", "is_sensitive", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class TagSerializer(CategorySerializer):
    class Meta(CategorySerializer.Meta):
        model = Tag


class AssetSerializer(CoreSerializer):
    thumbnail_url = serializers.SerializerMethodField()
    preview_url = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    categories = serializers.SerializerMethodField()
    tags = serializers.SerializerMethodField()
    category_ids = ClassifiedRelatedField(
        queryset=Category.objects.all(),
        many=True,
        source="categories",
        write_only=True,
        required=False,
    )
    tag_ids = ClassifiedRelatedField(
        queryset=Tag.objects.all(), many=True, source="tags", write_only=True, required=False
    )

    class Meta:
        model = Asset
        fields = [
            "id",
            "original_filename",
            "media_type",
            "notes",
            "capture_date",
            "uploaded_by",
            "uploaded_at",
            "size_bytes",
            "width",
            "height",
            "duration_seconds",
            "is_sensitive",
            "categories",
            "tags",
            "category_ids",
            "tag_ids",
            "created_at",
            "updated_at",
            "processing_status",
            "processing_error",
            "processed_at",
            "media_metadata",
            "integrity_status",
            "integrity_checked_at",
            "thumbnail_url",
            "preview_url",
            "download_url",
        ]
        read_only_fields = [
            "id",
            "uploaded_by",
            "uploaded_at",
            "size_bytes",
            "width",
            "height",
            "duration_seconds",
            "created_at",
            "updated_at",
            "processing_status",
            "processing_error",
            "processed_at",
            "media_metadata",
            "integrity_status",
            "integrity_checked_at",
        ]

    def get_thumbnail_url(self, instance):
        if (
            instance.thumbnail_key
            and instance.thumbnail_key == instance.storage_key
            and not can_access(instance, self.context["request"].user, "download")
        ):
            return None
        return (
            f"/api/assets/{instance.pk}/thumbnail/"
            if instance.thumbnail_key
            and instance.integrity_status != "invalid"
            and can_access(instance, self.context["request"].user, "preview")
            else None
        )

    def get_preview_url(self, instance):
        if (
            instance.storage_key
            and (instance.media_type != "image" or instance.preview_key == instance.storage_key)
            and not can_access(instance, self.context["request"].user, "download")
        ):
            return None
        return (
            f"/api/assets/{instance.pk}/preview/"
            if instance.processing_status == "ready"
            and instance.preview_mime
            and instance.integrity_status != "invalid"
            and can_access(instance, self.context["request"].user, "preview")
            else None
        )

    def get_download_url(self, instance):
        return (
            f"/api/assets/{instance.pk}/download/"
            if instance.storage_key
            and can_access(instance, self.context["request"].user, "download")
            else None
        )

    def get_categories(self, instance):
        return self.visible_ids(instance, "categories")

    def get_tags(self, instance):
        return self.visible_ids(instance, "tags")
