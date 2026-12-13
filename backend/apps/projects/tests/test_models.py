from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.projects.models import (
    Assignment,
    Occurrence,
    Project,
    ProjectVersion,
    RecurringSchedule,
    Visitor,
)
from apps.projects.services import create_version

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("kind", ["recurring_occasion", "ongoing", "one_time"])
def test_project_types(editor, kind):
    project = Project.objects.create(name="Project", project_type=kind, created_by=editor)
    assert project.status == "active" and not project.is_sensitive


@pytest.mark.parametrize("kind", ["bad", "", "recurring"])
def test_invalid_project_type(editor, kind):
    with pytest.raises(ValidationError):
        Project.objects.create(name="Project", project_type=kind, created_by=editor)


def test_occurrences_and_multiple_visitors(occurrence):
    first = Visitor.objects.create(
        occurrence=occurrence,
        name="أحمد",
        rank="لواء",
        organization="وحدة داخلية",
        classification="internal",
    )
    second = Visitor.objects.create(
        occurrence=occurrence, name="Second visitor", classification="external"
    )
    assert list(occurrence.visitors.all()) == [first, second]
    occurrence.state = "skipped"
    occurrence.save()
    assert occurrence.state == "skipped"


def test_non_recurring_projects_reject_schedules(project):
    with pytest.raises(ValidationError):
        RecurringSchedule.objects.create(
            project=project, frequency="custom", start_date=date(2026, 11, 27)
        )


@pytest.mark.parametrize(
    "frequency,extra",
    [
        ("weekly", {"day_of_week": 4}),
        ("monthly", {"day_of_month": 15, "interval": 3}),
        ("custom", {"interval": 10}),
    ],
)
def test_schedule_definitions_without_event_generation(recurring, frequency, extra):
    schedule = RecurringSchedule.objects.create(
        project=recurring, frequency=frequency, start_date=date(2026, 11, 27), **extra
    )
    assert schedule.timezone == "Africa/Cairo"
    assert not recurring.occurrences.exists()


@pytest.mark.parametrize(
    "values",
    [
        {"interval": 0},
        {"frequency": "weekly"},
        {"frequency": "monthly"},
        {"timezone": "Invalid/Zone"},
        {"end_date": date(2020, 1, 1)},
        {"frequency": "weekly", "day_of_week": 7},
        {"day_of_month": 2},
    ],
)
def test_invalid_schedule_fields(recurring, values):
    data = {"project": recurring, "frequency": "custom", "start_date": date(2026, 11, 27), **values}
    with pytest.raises(ValidationError):
        RecurringSchedule.objects.create(**data)


def test_db_schedule_requires_weekday_even_with_sql_nulls(recurring):
    schedule = RecurringSchedule.objects.create(
        project=recurring, frequency="custom", start_date=date(2026, 11, 27)
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        RecurringSchedule.objects.filter(pk=schedule.pk).update(frequency="weekly")


def test_previous_reference_must_be_earlier_same_project(occurrence, later_occurrence, project):
    later_occurrence.previous_occurrence = occurrence
    later_occurrence.save()
    occurrence.previous_occurrence = later_occurrence
    with pytest.raises(ValidationError):
        occurrence.save()
    occurrence.previous_occurrence = occurrence
    with pytest.raises(ValidationError):
        occurrence.save()


def test_parent_and_version_identity_cannot_be_rewritten(occurrence, project, editor):
    occurrence.project = project
    with pytest.raises(ValidationError):
        occurrence.save()
    version = create_version(data={"project": project}, actor=editor)
    version.number = 30
    with pytest.raises(ValidationError):
        version.save()
    project.project_type = "one_time"
    with pytest.raises(ValidationError):
        project.save()


def test_invalid_foreign_keys_return_validation_errors(editor):
    with pytest.raises(ValidationError):
        Occurrence.objects.create(
            project_id=9999999, title="Invalid", starts_at="2026-11-27T10:00:00Z", created_by=editor
        )


def test_asset_reuse_across_projects_occurrences_versions(
    project, recurring, occurrence, later_occurrence, asset, editor
):
    project.assets.add(asset)
    recurring.assets.add(asset)
    occurrence.assets.add(asset)
    later_occurrence.assets.add(asset)
    first = create_version(data={"project": project, "assets": [asset]}, actor=editor)
    second = create_version(data={"project": project, "assets": [asset]}, actor=editor)
    assert first.number == 1 and second.number == 2
    assert (
        asset.projects.count() == 2
        and asset.occurrences.count() == 2
        and asset.versions.count() == 2
    )


def test_recurring_versions_number_independently(occurrence, later_occurrence, recurring, editor):
    first = create_version(data={"project": recurring, "occurrence": occurrence}, actor=editor)
    second = create_version(
        data={"project": recurring, "occurrence": later_occurrence}, actor=editor
    )
    assert first.number == second.number == 1
    with pytest.raises(ValidationError):
        create_version(data={"project": recurring}, actor=editor)


def test_version_project_occurrence_consistency(project, occurrence, editor):
    with pytest.raises(ValidationError):
        ProjectVersion.objects.create(
            project=project, occurrence=occurrence, number=1, created_by=editor
        )


@pytest.mark.parametrize("target", ["project", "occurrence", "version"])
def test_assignment_targets_and_duplicates(project, occurrence, editor, target):
    version = create_version(data={"project": project}, actor=editor)
    record = {"project": project, "occurrence": occurrence, "version": version}[target]
    assignment = Assignment.objects.create(user=editor, role="photographer", **{target: record})
    assert assignment.user == editor
    with pytest.raises(ValidationError):
        Assignment.objects.create(user=editor, role="photographer", **{target: record})


def test_assignments_exactly_one_target_and_active_user(project, occurrence, editor):
    for targets in [{}, {"project": project, "occurrence": occurrence}]:
        with pytest.raises(ValidationError):
            Assignment.objects.create(user=editor, role="editor", **targets)
    editor.is_active = False
    editor.save()
    with pytest.raises(ValidationError):
        Assignment.objects.create(user=editor, role="editor", project=project)


def test_assignment_db_constraint(project, editor):
    record = Assignment.objects.create(user=editor, role="editor", project=project)
    with pytest.raises(IntegrityError), transaction.atomic():
        Assignment.objects.filter(pk=record.pk).update(project=None)
