import uuid
from pathlib import PurePosixPath

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models.functions import Lower

from apps.core.models import ClassifiedModel, validate_nonblank


class Taxonomy(ClassifiedModel):
    name = models.CharField(max_length=100, validators=[validate_nonblank])
    description = models.TextField(blank=True)

    class Meta:
        abstract = True
        ordering = ["name", "pk"]

    def clean(self):
        super().clean()
        if isinstance(self.name, str):
            self.name = self.name.strip()

    def __str__(self):
        return self.name


class Category(Taxonomy):
    class Meta(Taxonomy.Meta):
        abstract = False
        constraints = [models.UniqueConstraint(Lower("name"), name="category_name_ci_unique")]


class Tag(Taxonomy):
    class Meta(Taxonomy.Meta):
        abstract = False
        constraints = [models.UniqueConstraint(Lower("name"), name="tag_name_ci_unique")]


def validate_filename(value):
    validate_nonblank(value)
    if any(character in value for character in "/\\:") or any(ord(c) < 32 for c in value):
        raise ValidationError("Use a filename without a filesystem path or control characters.")
    if value in (".", ".."):
        raise ValidationError("Invalid filename.")


def validate_storage_key(value):
    if value and (
        value.startswith(("/", "\\"))
        or "\\" in value
        or ":" in value
        or ".." in PurePosixPath(value).parts
    ):
        raise ValidationError("Storage references must be relative keys within private storage.")


class Asset(ClassifiedModel):
    class ProcessingStatus(models.TextChoices):
        NO_FILE = "no_file", "No file"
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        QUEUE_FAILED = "queue_failed", "Queue unavailable"

    class MediaType(models.TextChoices):
        IMAGE = "image", "Image"
        VIDEO = "video", "Video"
        AUDIO = "audio", "Audio"
        PROJECT_FILE = "project_file", "Editing project file"

    original_filename = models.CharField(max_length=255, validators=[validate_filename])
    media_type = models.CharField(max_length=20, choices=MediaType.choices)
    notes = models.TextField(blank=True)
    capture_date = models.DateTimeField(null=True, blank=True, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assets"
    )
    uploaded_at = models.DateTimeField(null=True, blank=True)
    # Set by trusted media services in Phase 4, never accepted or returned by metadata API.
    storage_key = models.CharField(max_length=1024, blank=True, validators=[validate_storage_key])
    thumbnail_key = models.CharField(max_length=1024, blank=True, validators=[validate_storage_key])
    checksum = models.CharField(
        max_length=64,
        blank=True,
        validators=[RegexValidator(r"^[0-9a-f]{64}$", "Expected a lowercase SHA-256 checksum.")],
    )
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    height = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    duration_seconds = models.DecimalField(
        max_digits=16, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    categories = models.ManyToManyField(Category, blank=True, related_name="assets")
    tags = models.ManyToManyField(Tag, blank=True, related_name="assets")
    preview_key = models.CharField(max_length=1024, blank=True, validators=[validate_storage_key])
    preview_mime = models.CharField(max_length=80, blank=True)
    processing_status = models.CharField(
        max_length=20, choices=ProcessingStatus.choices, default="no_file", db_index=True
    )
    processing_error = models.CharField(max_length=80, blank=True)
    processing_token = models.UUIDField(null=True, blank=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    media_metadata = models.JSONField(default=dict, blank=True)
    integrity_status = models.CharField(
        max_length=10,
        choices=[("unknown", "Unknown"), ("valid", "Valid"), ("invalid", "Invalid")],
        default="unknown",
    )
    integrity_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            GinIndex(
                SearchVector("original_filename", "notes", config="simple"), name="asset_search_gin"
            ),
            models.Index(fields=["uploaded_at", "id"], name="asset_upload_date_idx"),
            models.Index(fields=["media_type", "created_at"], name="asset_type_date_idx"),
            models.Index(
                fields=["checksum"], condition=~models.Q(checksum=""), name="asset_checksum_idx"
            ),
            models.Index(fields=["original_filename"], name="asset_filename_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(media_type__in=["image", "video", "audio", "project_file"]),
                name="asset_valid_type",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(width__isnull=True, height__isnull=True)
                    | models.Q(width__isnull=False, height__isnull=False, width__gt=0, height__gt=0)
                ),
                name="asset_dimension_pair",
            ),
            models.CheckConstraint(
                condition=models.Q(duration_seconds__isnull=True)
                | models.Q(duration_seconds__gte=0),
                name="asset_duration_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if (self.width is None) != (self.height is None):
            raise ValidationError({"width": "Width and height must be provided together."})
        if self.pk:
            previous = (
                Asset.objects.filter(pk=self.pk)
                .values("storage_key", "original_filename", "media_type")
                .first()
            )
            if (
                previous
                and previous["storage_key"]
                and (
                    previous["original_filename"] != self.original_filename
                    or previous["media_type"] != self.media_type
                )
            ):
                raise ValidationError(
                    "An attached file's original name and media type are immutable."
                )

    def __str__(self):
        return self.original_filename


class UploadSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="media_uploads"
    )
    filename = models.CharField(max_length=255, validators=[validate_filename])
    expected_size = models.PositiveBigIntegerField()
    offset = models.PositiveBigIntegerField(default=0)
    staging_key = models.CharField(max_length=1024, validators=[validate_storage_key])
    options = models.JSONField(default=dict, blank=True)
    state = models.CharField(
        max_length=12,
        choices=[("receiving", "Receiving"), ("complete", "Complete"), ("cancelled", "Cancelled")],
        default="receiving",
    )
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.PROTECT)
    duplicate = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expected_size__gt=0), name="upload_size_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(offset__lte=models.F("expected_size")),
                name="upload_offset_bounded",
            ),
        ]


class ImportJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    root_alias = models.CharField(max_length=100)
    subdirectory = models.CharField(max_length=500, blank=True)
    is_sensitive = models.BooleanField(default=True)
    state = models.CharField(max_length=20, default="pending", db_index=True)
    scanned = models.PositiveIntegerField(default=0)
    imported = models.PositiveIntegerField(default=0)
    duplicates = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=80, blank=True)
    assets = models.ManyToManyField(Asset, blank=True, related_name="import_jobs")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class AssetSourcePath(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="source_paths")
    import_job = models.ForeignKey(ImportJob, on_delete=models.PROTECT)
    root_alias = models.CharField(max_length=100)
    relative_path = models.TextField()
    path_sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "root_alias", "path_sha256"], name="asset_unique_source_path"
            )
        ]
