"""Bounded, idempotent scheduling and permission-aware automation services."""

from datetime import datetime, timedelta
from datetime import timezone as utc
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.assets.models import Asset
from apps.core.access import can_access, can_view_record, visible_classified
from apps.users.models import User

from .models import (
    Assignment,
    CaptureLink,
    Delivery,
    GeneratedOccurrence,
    Notification,
    Occurrence,
    Project,
    RecurringSchedule,
)
from .workflow_services import event, lock_project, require_actor


def dates_for(schedule, start, end):
    if end < start or (end - start).days > 366:
        raise ValidationError("Choose a date range of at most 367 days.")
    day = max(start, schedule.start_date)
    end = min(end, schedule.end_date) if schedule.end_date else end
    first_weekday = schedule.start_date + timedelta(
        days=((schedule.day_of_week or 0) - schedule.start_date.weekday()) % 7
    )
    while day <= end:
        elapsed = (day - schedule.start_date).days
        months = (day.year - schedule.start_date.year) * 12 + day.month - schedule.start_date.month
        matches = (
            schedule.frequency == "weekly"
            and day.weekday() == schedule.day_of_week
            and (day - first_weekday).days % (7 * schedule.interval) == 0
            or schedule.frequency == "monthly"
            and day.day == schedule.day_of_month
            and months % schedule.interval == 0
            or schedule.frequency == "custom"
            and elapsed % schedule.interval == 0
        )
        if matches:
            local = datetime.combine(day, schedule.starts_time, ZoneInfo(schedule.timezone))
            # Nonexistent DST wall times are skipped; repeated wall times choose fold=0.
            if local.astimezone(utc.utc).astimezone(local.tzinfo).replace(
                tzinfo=None
            ) == local.replace(tzinfo=None):
                yield day, local
        day += timedelta(days=1)


@transaction.atomic
def generate(*, schedule_id, start, end, actor=None):
    reference = RecurringSchedule.objects.get(pk=schedule_id)
    actor = (
        require_actor(actor or reference.created_by) if (actor or reference.created_by) else None
    )
    if actor is None:
        return []
    project = lock_project(reference.project_id, actor)
    schedule = RecurringSchedule.objects.select_for_update().get(pk=schedule_id)
    if not schedule.enabled or project.status != "active":
        return []
    result = []
    for day, starts in dates_for(schedule, start, end):
        slot = GeneratedOccurrence.objects.filter(schedule=schedule, date=day).first()
        if slot:
            continue
        occurrence = Occurrence.objects.filter(project=project, starts_at=starts).first()
        if occurrence is None:
            previous = (
                Occurrence.objects.filter(project=project, starts_at__lt=starts)
                .exclude(state="skipped")
                .order_by("-starts_at", "-pk")
                .first()
            )
            occurrence = Occurrence.objects.create(
                project=project,
                title=f"{project.name[:170]} — {day.isoformat()}",
                starts_at=starts,
                created_by=actor,
                reminder_hours=schedule.reminder_hours,
                previous_occurrence=previous,
            )
            event(
                project=project, occurrence=occurrence, actor=actor, action="occurrence_generated"
            )
        GeneratedOccurrence.objects.create(schedule=schedule, date=day, occurrence=occurrence)
        result.append(occurrence.pk)
    return result


def recipients(project, occurrence=None):
    users = {project.created_by_id}
    if occurrence:
        users.add(occurrence.created_by_id)
    assignments = Assignment.objects.filter(
        Q(project=project) | Q(occurrence=occurrence) if occurrence else Q(project=project)
    )
    users.update(assignments.values_list("user_id", flat=True))
    if occurrence:
        users.update(
            Assignment.objects.filter(version__occurrence=occurrence).values_list(
                "user_id", flat=True
            )
        )
    else:
        users.update(
            Assignment.objects.filter(version__project=project).values_list("user_id", flat=True)
        )
    return [
        user
        for user in User.objects.filter(pk__in=users, is_active=True)
        if can_view_record(project, user)
    ]


@transaction.atomic
def notify(user, key, defaults):
    # Serialize deduplication before ValidatedModel's pre-insert uniqueness checks.
    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.is_active or not can_view_record(defaults["project"], user):
        return False
    return Notification.objects.get_or_create(user=user, key=key, defaults=defaults)[1]


@transaction.atomic
def suggest(occurrence, asset, actor):
    actor = require_actor(actor)
    project = lock_project(occurrence.project_id, actor)
    occurrence = Occurrence.objects.select_for_update().get(pk=occurrence.pk)
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    if (
        occurrence.state in ("done", "skipped")
        or not can_view_record(asset, actor)
        or asset.is_sensitive != project.is_sensitive
    ):
        return False
    return CaptureLink.objects.get_or_create(occurrence=occurrence, asset=asset)[1]


def reminders(now=None):
    now = now or timezone.now()
    count = 0
    for occurrence in (
        Occurrence.objects.select_related("project", "created_by")
        .filter(project__status="active")
        .exclude(state__in=["done", "skipped"])
        .iterator()
    ):
        signals = []
        if (
            occurrence.starts_at - timedelta(hours=occurrence.reminder_hours)
            <= now
            < occurrence.starts_at
        ):
            signals.append(("reminder", occurrence.starts_at.isoformat()))
        if (
            occurrence.deadline
            and occurrence.deadline < now
            and not Delivery.objects.filter(
                version__occurrence=occurrence, status="delivered"
            ).exists()
        ):
            signals.append(("overdue", occurrence.deadline.isoformat()))
        for kind, instant in signals:
            for user in recipients(occurrence.project, occurrence):
                created = notify(
                    user,
                    f"occ:{occurrence.pk}:{kind}:{instant}",
                    {
                        "project": occurrence.project,
                        "occurrence": occurrence,
                        "kind": kind,
                    },
                )
                count += created
    for project in (
        Project.objects.filter(status="active", deadline__isnull=False)
        .exclude(production_status="ready")
        .iterator()
    ):
        if not project.deadline - timedelta(hours=24) <= now:
            continue
        kind = "overdue" if project.deadline < now else "reminder"
        for user in recipients(project):
            created = notify(
                user,
                f"project:{project.pk}:{kind}:{project.deadline.isoformat()}",
                {"project": project, "kind": kind},
            )
            count += created
    return count


def capture_window(occurrence):
    slot = occurrence.generation_slots.select_related("schedule").first()
    zone = ZoneInfo(slot.schedule.timezone) if slot else timezone.get_default_timezone()
    day = occurrence.starts_at.astimezone(zone).date()
    return datetime.combine(day, datetime.min.time(), zone), datetime.combine(
        day + timedelta(days=1), datetime.min.time(), zone
    )


@transaction.atomic
def resolve_link(*, link_id, actor, accept):
    actor = require_actor(actor)
    reference = CaptureLink.objects.select_related("occurrence").get(pk=link_id)
    project = lock_project(reference.occurrence.project_id, actor)
    occurrence = Occurrence.objects.select_for_update().get(pk=reference.occurrence_id)
    link = CaptureLink.objects.select_for_update().select_related("asset").get(pk=link_id)
    if not can_view_record(link.asset, actor):
        raise ValidationError("Asset is not available.")
    if link.status != "pending":
        return link
    if accept:
        start, end = capture_window(occurrence)
        if not link.asset.capture_date or not start <= link.asset.capture_date < end:
            raise ValidationError("The capture date no longer matches this occurrence day.")
        if occurrence.state in ("done", "skipped"):
            raise ValidationError("Closed/skipped occurrences cannot accept capture links.")
        occurrence.assets.add(link.asset)
    link.status = "accepted" if accept else "dismissed"
    link.resolved_by = actor
    link.resolved_at = timezone.now()
    link.save()
    event(
        project=project,
        occurrence=occurrence,
        actor=actor,
        action="capture_link_accepted" if accept else "capture_link_dismissed",
    )
    return link


def capture_links(now=None):
    now = now or timezone.now()
    count = 0
    occurrences = (
        Occurrence.objects.select_related("project", "created_by")
        .filter(
            project__status="active",
            starts_at__gte=now - timedelta(days=90),
            starts_at__lte=now + timedelta(days=45),
        )
        .exclude(state__in=["done", "skipped"])
    )
    for occurrence in occurrences.iterator():
        actor = occurrence.created_by
        if (
            not actor.is_active
            or actor.effective_role not in ("editor", "administrator")
            or not can_access(occurrence.project, actor, "edit")
        ):
            continue
        start, end = capture_window(occurrence)
        assets = (
            visible_classified(
                Asset.objects.filter(capture_date__gte=start, capture_date__lt=end), actor
            )
            .filter(is_sensitive=occurrence.project.is_sensitive)
            .exclude(occurrences=occurrence)
        )
        # Batch only unseen candidates, so repeated ticks eventually cover larger imports.
        for asset in assets.exclude(capture_links__occurrence=occurrence).order_by("pk")[:500]:
            created = suggest(occurrence, asset, actor)
            count += created
        if occurrence.auto_link_capture:
            # A competing occurrence makes that day's association ambiguous.
            competing = (
                Occurrence.objects.filter(
                    starts_at__gte=start, starts_at__lt=end, project__status="active"
                )
                .exclude(state__in=["done", "skipped"])
                .exclude(pk=occurrence.pk)
                .exists()
            )
            if not competing:
                for link in occurrence.capture_links.filter(status="pending").select_related(
                    "asset"
                )[:500]:
                    if (
                        can_view_record(link.asset, actor)
                        and link.asset.is_sensitive == occurrence.project.is_sensitive
                        and link.asset.capture_date
                        and start <= link.asset.capture_date < end
                    ):
                        resolve_link(link_id=link.pk, actor=actor, accept=True)
    return count
