from django.urls import path
from rest_framework.routers import DefaultRouter

from .calendar_api import CalendarView, CaptureLinkViewSet, NotificationViewSet
from .views import (
    AssigneeViewSet,
    AssignmentViewSet,
    OccurrenceViewSet,
    ProjectViewSet,
    ScheduleViewSet,
    VersionViewSet,
    VisitorViewSet,
)
from .workflow_api import DeliveryViewSet, WorkflowActivityViewSet

router = DefaultRouter()
for prefix, view, name in [
    ("projects", ProjectViewSet, "project"),
    ("schedules", ScheduleViewSet, "schedule"),
    ("occurrences", OccurrenceViewSet, "occurrence"),
    ("visitors", VisitorViewSet, "visitor"),
    ("versions", VersionViewSet, "version"),
    ("assignments", AssignmentViewSet, "assignment"),
    ("assignees", AssigneeViewSet, "assignee"),
    ("deliveries", DeliveryViewSet, "delivery"),
    ("workflow-activities", WorkflowActivityViewSet, "workflow-activity"),
    ("notifications", NotificationViewSet, "notification"),
    ("capture-links", CaptureLinkViewSet, "capture-link"),
]:
    router.register(prefix, view, basename=name)
urlpatterns = [path("calendar/", CalendarView.as_view(), name="calendar")] + router.urls
