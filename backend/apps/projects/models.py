from datetime import date, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import ClassifiedModel, ValidatedModel, related, validate_nonblank


class ProductionStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    FILMED = "filmed", "Filmed"
    EDITING = "editing", "Editing"
    READY = "ready", "Ready"


class Project(ClassifiedModel):
    class Type(models.TextChoices):
        RECURRING = "recurring_occasion", "Recurring occasion"
        ONGOING = "ongoing", "Ongoing"
        ONE_TIME = "one_time", "One-time"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    name = models.CharField(max_length=200, validators=[validate_nonblank])
    description = models.TextField(blank=True)
    project_type = models.CharField(max_length=25, choices=Type.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    deadline = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_projects"
    )
    assets = models.ManyToManyField("assets.Asset", blank=True, related_name="projects")
    production_status = models.CharField(
        max_length=15, choices=ProductionStatus.choices, default="planned"
    )

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["project_type", "status"], name="project_type_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(production_status__in=ProductionStatus.values),
                name="project_production_valid",
            ),
            models.CheckConstraint(
                condition=Q(project_type__in=["recurring_occasion", "ongoing", "one_time"]),
                name="project_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["active", "archived"]), name="project_valid_status"
            ),
        ]

    def clean(self):
        super().clean()
        if self.pk:
            old = Project.objects.filter(pk=self.pk).values_list("project_type", flat=True).first()
            if (
                old
                and old != self.project_type
                and (
                    Occurrence.all_objects.filter(project_id=self.pk).exists()
                    or ProjectVersion.all_objects.filter(project_id=self.pk).exists()
                    or RecurringSchedule.all_objects.filter(project_id=self.pk).exists()
                )
            ):
                raise ValidationError(
                    {"project_type": "Project type is fixed after dependent records are created."}
                )

    def __str__(self):
        return self.name


class RecurringSchedule(ValidatedModel):
    immutable_fields = ("project_id",)

    class Frequency(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        CUSTOM = "custom", "Custom interval in days"

    project = models.OneToOneField(Project, on_delete=models.PROTECT, related_name="schedule")
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    interval = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    day_of_week = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(6)]
    )
    day_of_month = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    timezone = models.CharField(max_length=64, default="Africa/Cairo")
    enabled = models.BooleanField(default=True)
    starts_time = models.TimeField(default=time(10, 0))
    reminder_hours = models.PositiveSmallIntegerField(
        default=24, validators=[MaxValueValidator(8760)]
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="owned_schedules",
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=Q(interval__gte=1), name="schedule_interval_positive"),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="schedule_date_order",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        frequency="weekly",
                        day_of_week__gte=0,
                        day_of_week__isnull=False,
                        day_of_week__lte=6,
                        day_of_month__isnull=True,
                    )
                    | Q(
                        frequency="monthly",
                        day_of_month__gte=1,
                        day_of_month__isnull=False,
                        day_of_month__lte=31,
                        day_of_week__isnull=True,
                    )
                    | Q(frequency="custom", day_of_week__isnull=True, day_of_month__isnull=True)
                ),
                name="schedule_frequency_fields",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        project = related(self, "project")
        if project and project.project_type != Project.Type.RECURRING:
            errors["project"] = "Schedules require a recurring-occasion project."
        if (
            isinstance(self.end_date, date)
            and isinstance(self.start_date, date)
            and self.end_date < self.start_date
        ):
            errors["end_date"] = "End date must not precede start date."
        if self.frequency == self.Frequency.WEEKLY:
            if self.day_of_week is None or self.day_of_month is not None:
                errors["day_of_week"] = "Weekly schedules require only a weekday (Monday=0)."
        elif self.frequency == self.Frequency.MONTHLY:
            if self.day_of_month is None or self.day_of_week is not None:
                errors["day_of_month"] = "Monthly schedules require only a day of month."
        elif self.day_of_week is not None or self.day_of_month is not None:
            errors["frequency"] = (
                "Custom day intervals must not specify weekday/month-day selectors."
            )
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            errors["timezone"] = "Unknown IANA timezone."
        if errors:
            raise ValidationError(errors)


class Occurrence(ValidatedModel):
    immutable_fields = ("project_id",)

    class State(models.TextChoices):
        PLANNED = "planned", "Planned"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"
        SKIPPED = "skipped", "Skipped"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="occurrences")
    title = models.CharField(max_length=200, validators=[validate_nonblank])
    starts_at = models.DateTimeField()
    deadline = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=15, choices=State.choices, default=State.PLANNED)
    notes = models.TextField(blank=True)
    auto_link_capture = models.BooleanField(default=False)
    reminder_hours = models.PositiveSmallIntegerField(
        default=24, validators=[MaxValueValidator(8760)]
    )
    previous_occurrence = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="following_occurrences",
    )
    final_asset = models.ForeignKey(
        "assets.Asset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="final_for_occurrences",
    )
    assets = models.ManyToManyField("assets.Asset", blank=True, related_name="occurrences")
    production_status = models.CharField(
        max_length=15, choices=ProductionStatus.choices, default="planned"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_occurrences"
    )

    class Meta:
        ordering = ["starts_at", "pk"]
        indexes = [
            models.Index(fields=["project", "starts_at"], name="occurrence_project_date_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(production_status__in=ProductionStatus.values),
                name="occurrence_production_valid",
            ),
            models.CheckConstraint(
                condition=Q(state__in=["planned", "in_progress", "done", "skipped"]),
                name="occurrence_valid_state",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.pk
            and isinstance(self.starts_at, datetime)
            and Occurrence.all_objects.filter(
                previous_occurrence_id=self.pk, starts_at__lte=self.starts_at
            ).exists()
        ):
            raise ValidationError(
                {"starts_at": "Keep this occurrence earlier than its following references."}
            )
        if self.previous_occurrence_id:
            previous = related(self, "previous_occurrence")
            if previous is None:
                return
            if previous.pk == self.pk or previous.project_id != self.project_id:
                raise ValidationError(
                    {"previous_occurrence": "Reference a different occurrence of the same project."}
                )
            if isinstance(self.starts_at, datetime) and previous.starts_at >= self.starts_at:
                raise ValidationError(
                    {"previous_occurrence": "The referenced occurrence must be earlier."}
                )


class Visitor(ValidatedModel):
    immutable_fields = ("occurrence_id",)

    class Classification(models.TextChoices):
        INTERNAL = "internal", "Internal"
        EXTERNAL = "external", "External"

    occurrence = models.ForeignKey(Occurrence, on_delete=models.PROTECT, related_name="visitors")
    name = models.CharField(max_length=200, validators=[validate_nonblank])
    rank = models.CharField(max_length=100, blank=True)
    organization = models.CharField(max_length=200, blank=True)
    classification = models.CharField(max_length=10, choices=Classification.choices)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(classification__in=["internal", "external"]),
                name="visitor_valid_classification",
            )
        ]


class ProjectVersion(ValidatedModel):
    class ApprovalStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"

    immutable_fields = ("project_id", "occurrence_id", "number")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="versions")
    occurrence = models.ForeignKey(
        Occurrence, on_delete=models.PROTECT, null=True, blank=True, related_name="versions"
    )
    number = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    changelog = models.TextField(blank=True)
    assets = models.ManyToManyField("assets.Asset", blank=True, related_name="versions")
    output_asset = models.ForeignKey(
        "assets.Asset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="output_for_versions",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_versions"
    )
    approval_status = models.CharField(
        max_length=20, choices=ApprovalStatus.choices, default="pending", db_index=True
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_checksum = models.CharField(max_length=64, blank=True)
    submitted_size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    workflow_revision = models.PositiveIntegerField(default=0)
    current_review = models.ForeignKey(
        "VersionReview",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="current_for_versions",
    )

    class Meta:
        ordering = ["-number", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    approval_status__in=["pending", "approved", "rejected", "changes_requested"]
                ),
                name="version_approval_valid",
            ),
            models.CheckConstraint(condition=Q(number__gte=1), name="version_positive_number"),
            models.UniqueConstraint(
                fields=["project", "number"],
                condition=Q(occurrence__isnull=True),
                name="project_version_number_unique",
            ),
            models.UniqueConstraint(
                fields=["occurrence", "number"],
                condition=Q(occurrence__isnull=False),
                name="occurrence_version_number_unique",
            ),
        ]
        indexes = [models.Index(fields=["project", "created_at"], name="version_project_date_idx")]

    def clean(self):
        super().clean()
        if self.approval_status != "pending" and (
            not self.submitted_at or not self.current_review_id
        ):
            raise ValidationError(
                "A review decision requires a submitted version and review record."
            )
        review = related(self, "current_review")
        if review and (review.version_id != self.pk or review.status != self.approval_status):
            raise ValidationError("The current review must match this version and approval status.")
        if self.submitted_at and (
            not self.output_asset_id
            or len(self.submitted_checksum) != 64
            or self.submitted_size_bytes is None
        ):
            raise ValidationError("Submitted versions require an output integrity snapshot.")
        if self.pk:
            frozen = [
                "output_asset_id",
                "changelog",
                "submitted_at",
                "submitted_checksum",
                "submitted_size_bytes",
            ]
            old = type(self).objects.filter(pk=self.pk).values(*frozen).first()
            if (
                old
                and old["submitted_at"] is not None
                and any(old[field] != getattr(self, field) for field in frozen)
            ):
                raise ValidationError(
                    "Submitted version content is immutable. Create a new version."
                )
        occurrence = related(self, "occurrence")
        project = related(self, "project")
        if occurrence and occurrence.project_id != self.project_id:
            raise ValidationError(
                {"occurrence": "Occurrence and version must belong to the same project."}
            )
        if project and project.project_type == Project.Type.RECURRING and not self.occurrence_id:
            raise ValidationError(
                {"occurrence": "Recurring project versions require an occurrence."}
            )


class Assignment(ValidatedModel):
    immutable_fields = ("project_id", "occurrence_id", "version_id")

    class Role(models.TextChoices):
        PHOTOGRAPHER = "photographer", "Photographer"
        EDITOR = "editor", "Editor"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assignments"
    )
    role = models.CharField(max_length=15, choices=Role.choices)
    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, null=True, blank=True, related_name="assignments"
    )
    occurrence = models.ForeignKey(
        Occurrence, on_delete=models.PROTECT, null=True, blank=True, related_name="assignments"
    )
    version = models.ForeignKey(
        ProjectVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="assignments"
    )
    due_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(project__isnull=False, occurrence__isnull=True, version__isnull=True)
                    | Q(project__isnull=True, occurrence__isnull=False, version__isnull=True)
                    | Q(project__isnull=True, occurrence__isnull=True, version__isnull=False)
                ),
                name="assignment_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=Q(role__in=["photographer", "editor"]), name="assignment_valid_role"
            ),
            *[
                models.UniqueConstraint(
                    fields=[target, "user", "role"],
                    condition=Q(**{target + "__isnull": False}),
                    name=f"assignment_{target}_unique",
                )
                for target in ["project", "occurrence", "version"]
            ],
        ]

    def clean(self):
        super().clean()
        if (
            sum(
                value is not None
                for value in [self.project_id, self.occurrence_id, self.version_id]
            )
            != 1
        ):
            raise ValidationError(
                "An assignment must target exactly one project, occurrence or version."
            )
        user = related(self, "user")
        if user and not user.is_active:
            raise ValidationError({"user": "Assignments require an active account."})


class AppendOnlyRecord(ValidatedModel):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("History records cannot be changed.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("History records cannot be deleted.")


class VersionReview(AppendOnlyRecord):
    version = models.ForeignKey(ProjectVersion, on_delete=models.PROTECT, related_name="reviews")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="version_reviews"
    )
    status = models.CharField(max_length=20, choices=ProjectVersion.ApprovalStatus.choices)
    comment = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField()

    class Meta:
        ordering = ["-reviewed_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "revision"], name="review_version_revision_unique"
            ),
            models.CheckConstraint(
                condition=Q(status__in=ProjectVersion.ApprovalStatus.values),
                name="review_status_valid",
            ),
        ]


class Delivery(ValidatedModel):
    class Kind(models.TextChoices):
        PRESENTATION = "internal_presentation", "Internal presentation to leadership"
        INTERNAL = "internal_delivery", "Internal delivery"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    immutable_fields = ("version_id", "approval_id", "recipient", "kind", "notes", "created_by_id")
    version = models.ForeignKey(ProjectVersion, on_delete=models.PROTECT, related_name="deliveries")
    approval = models.ForeignKey(VersionReview, on_delete=models.PROTECT, related_name="deliveries")
    recipient = models.CharField(max_length=200, validators=[validate_nonblank])
    kind = models.CharField(max_length=25, choices=Kind.choices)
    status = models.CharField(
        max_length=15, choices=Status.choices, default="pending", db_index=True
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_deliveries"
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="completed_deliveries",
        null=True,
        blank=True,
    )
    delivered_at = models.DateTimeField(null=True, blank=True)
    workflow_revision = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["pending", "delivered", "cancelled"]),
                name="delivery_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["internal_presentation", "internal_delivery"]),
                name="delivery_kind_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="delivered", delivered_at__isnull=False, completed_by__isnull=False)
                    | Q(status__in=["pending", "cancelled"], delivered_at__isnull=True)
                ),
                name="delivery_completion_valid",
            ),
        ]

    def clean(self):
        super().clean()
        if self.pk:
            fields = ["status", "completed_by_id", "delivered_at", "workflow_revision"]
            previous = type(self).objects.filter(pk=self.pk).values(*fields).first()
            if (
                previous
                and previous["status"] != "pending"
                and any(previous[field] != getattr(self, field) for field in fields)
            ):
                raise ValidationError("Completed or cancelled delivery records cannot be changed.")
        approval = related(self, "approval")
        if approval and (approval.version_id != self.version_id or approval.status != "approved"):
            raise ValidationError(
                {"approval": "Delivery requires an approval for the same version."}
            )


class WorkflowActivity(AppendOnlyRecord):
    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name="workflow_activities"
    )
    occurrence = models.ForeignKey(
        Occurrence,
        on_delete=models.PROTECT,
        related_name="workflow_activities",
        null=True,
        blank=True,
    )
    version = models.ForeignKey(
        ProjectVersion,
        on_delete=models.PROTECT,
        related_name="workflow_activities",
        null=True,
        blank=True,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="workflow_activities"
    )
    action = models.CharField(max_length=40)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["project", "created_at"], name="workflow_project_date_idx")]


class GeneratedOccurrence(ValidatedModel):
    schedule = models.ForeignKey(
        RecurringSchedule, on_delete=models.PROTECT, related_name="generated_slots"
    )
    date = models.DateField()
    occurrence = models.ForeignKey(
        Occurrence, on_delete=models.PROTECT, related_name="generation_slots"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "date"], name="generated_schedule_date_unique"
            )
        ]


class Notification(ValidatedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notifications"
    )
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="notifications")
    occurrence = models.ForeignKey(Occurrence, on_delete=models.PROTECT, null=True, blank=True)
    key = models.CharField(max_length=160)
    kind = models.CharField(
        max_length=30, choices=[("reminder", "Reminder"), ("overdue", "Overdue")]
    )
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="notification_user_key_unique")
        ]


class CaptureLink(ValidatedModel):
    occurrence = models.ForeignKey(
        Occurrence, on_delete=models.PROTECT, related_name="capture_links"
    )
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.PROTECT, related_name="capture_links"
    )
    status = models.CharField(
        max_length=12,
        choices=[("pending", "Pending"), ("accepted", "Accepted"), ("dismissed", "Dismissed")],
        default="pending",
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["occurrence", "asset"], name="capture_occurrence_asset_unique"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["pending", "accepted", "dismissed"]),
                name="capture_link_status_valid",
            ),
        ]
