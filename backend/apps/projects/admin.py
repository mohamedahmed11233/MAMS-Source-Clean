from django.contrib import admin

from apps.core.admin import CoreInspectionAdmin

from .models import (
    Assignment,
    CaptureLink,
    Delivery,
    GeneratedOccurrence,
    Notification,
    Occurrence,
    Project,
    ProjectVersion,
    RecurringSchedule,
    VersionReview,
    Visitor,
    WorkflowActivity,
)

admin.site.register(
    [
        Project,
        Occurrence,
        ProjectVersion,
        RecurringSchedule,
        Visitor,
        Assignment,
        CaptureLink,
        GeneratedOccurrence,
        Notification,
        Delivery,
        VersionReview,
        WorkflowActivity,
    ],
    CoreInspectionAdmin,
)
