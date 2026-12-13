from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.db import connections
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assets.models import Tag
from apps.projects.automation import capture_links, dates_for, generate, reminders
from apps.projects.models import (
    Assignment,
    CaptureLink,
    GeneratedOccurrence,
    Notification,
    Occurrence,
    RecurringSchedule,
)
from apps.projects.tasks import automation_tick
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def schedule(recurring, editor):
    return RecurringSchedule.objects.create(
        project=recurring,
        created_by=editor,
        frequency="weekly",
        day_of_week=4,
        start_date=date(2026, 11, 1),
    )


def test_friday_schedule_and_thursday_reminder(schedule, editor):
    generated = generate(
        schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30), actor=editor
    )
    assert len(generated) == 4
    assert (
        generate(
            schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30), actor=editor
        )
        == []
    )
    occurrence = Occurrence.objects.get(pk=generated[0])
    assert occurrence.starts_at.astimezone(ZoneInfo("Africa/Cairo")).weekday() == 4
    now = occurrence.starts_at - timedelta(hours=24)
    assert now.astimezone(ZoneInfo("Africa/Cairo")).weekday() == 3
    assert reminders(now) == 1 and reminders(now) == 0
    assert Notification.objects.get().user_id == editor.pk


@pytest.mark.parametrize(
    "frequency,interval,day,expected",
    [
        ("monthly", 1, 31, ["2026-01-31", "2026-03-31"]),
        ("monthly", 2, 15, ["2026-01-15", "2026-03-15"]),
        ("monthly", 3, 15, ["2026-01-15"]),
        (
            "custom",
            20,
            None,
            ["2026-01-01", "2026-01-21", "2026-02-10", "2026-03-02", "2026-03-22"],
        ),
    ],
)
def test_monthly_custom_anchor_intervals(schedule, frequency, interval, day, expected):
    schedule.frequency = frequency
    schedule.interval = interval
    schedule.day_of_week = None
    schedule.day_of_month = day
    schedule.start_date = date(2026, 1, 1)
    assert [
        day.isoformat() for day, _ in dates_for(schedule, date(2026, 1, 1), date(2026, 3, 31))
    ] == expected


def test_start_end_boundaries_and_weekly_interval(schedule):
    schedule.interval = 2
    schedule.end_date = date(2026, 11, 20)
    assert [day.day for day, _ in dates_for(schedule, date(2026, 11, 1), date(2026, 12, 1))] == [
        6,
        20,
    ]


def test_dst_gap_is_skipped_and_overlap_uses_first_fold(schedule):
    from datetime import time

    schedule.frequency = "custom"
    schedule.day_of_week = None
    schedule.start_date = date(2026, 3, 29)
    schedule.timezone = "Europe/Berlin"
    schedule.starts_time = time(2, 30)
    assert list(dates_for(schedule, date(2026, 3, 29), date(2026, 3, 29))) == []
    assert list(dates_for(schedule, date(2026, 10, 25), date(2026, 10, 25)))[0][1].fold == 0


def test_disabled_archived_and_ownerless_schedules_do_not_generate(schedule, editor):
    schedule.enabled = False
    schedule.save()
    assert (
        generate(
            schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30), actor=editor
        )
        == []
    )
    schedule.enabled = True
    schedule.created_by = None
    schedule.save()
    assert generate(schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30)) == []
    schedule.project.status = "archived"
    schedule.project.save()
    assert (
        generate(
            schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30), actor=editor
        )
        == []
    )


def test_manual_occurrence_adopted_and_skipped_not_overwritten(schedule, editor):
    occurrence = Occurrence.objects.create(
        project=schedule.project,
        title="Manual visit",
        state="skipped",
        starts_at=datetime(2026, 11, 6, 10, tzinfo=ZoneInfo("Africa/Cairo")),
        created_by=editor,
    )
    assert generate(
        schedule_id=schedule.pk, start=date(2026, 11, 6), end=date(2026, 11, 6), actor=editor
    ) == [occurrence.pk]
    occurrence.refresh_from_db()
    assert occurrence.title == "Manual visit" and occurrence.state == "skipped"
    occurrence.starts_at += timedelta(hours=1)
    occurrence.save()
    assert (
        generate(
            schedule_id=schedule.pk, start=date(2026, 11, 6), end=date(2026, 11, 6), actor=editor
        )
        == []
    )


def test_calendar_projection_does_not_write_and_generated_events_replace_it(
    schedule, viewer_client, editor
):
    params = {"start": "2026-11-01", "end": "2026-11-30"}
    response = viewer_client.get("/api/calendar/", params)
    assert response.status_code == 200 and response.data["count"] == 4
    assert {event["kind"] for event in response.data["results"]} == {"scheduled"}
    assert not Occurrence.objects.exists()
    generate(schedule_id=schedule.pk, start=date(2026, 11, 1), end=date(2026, 11, 30), actor=editor)
    response = viewer_client.get("/api/calendar/", params)
    assert response.data["count"] == 4 and {
        event["kind"] for event in response.data["results"]
    } == {"occurrence"}
    assert response["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"start": "bad", "end": "2026-11-30"},
        {"start": "2026-11-30", "end": "2026-11-01"},
        {"start": "2026-01-01", "end": "2026-12-31"},
        {"start": "0001-01-01", "end": "0001-01-02"},
        {"start": "9999-01-01", "end": "9999-01-02"},
    ],
)
def test_calendar_invalid_bounds(viewer_client, params):
    assert viewer_client.get("/api/calendar/", params).status_code == 400


def test_private_calendar_counts_and_deadline_scopes(
    private_project, administrator, viewer_client, admin_client, project
):
    project.deadline = timezone.now()
    project.save()
    private_project.deadline = timezone.now()
    private_project.save()
    params = {"start": timezone.localdate().isoformat(), "end": timezone.localdate().isoformat()}
    public = viewer_client.get("/api/calendar/", params)
    assert public.data["count"] == 1 and private_project.name not in str(public.data)
    assert admin_client.get("/api/calendar/", params).data["count"] == 2
    assert APIClient().get("/api/calendar/", params).status_code == 403


def test_generation_permissions_and_owner_claim(editor_client, viewer_client, recurring, editor):
    data = {
        "project": recurring.pk,
        "frequency": "weekly",
        "day_of_week": 4,
        "start_date": "2026-11-01",
        "starts_time": "11:30",
        "reminder_hours": 12,
    }
    created = editor_client.post("/api/schedules/", data)
    assert created.status_code == 201, created.data
    schedule = RecurringSchedule.objects.get(pk=created.data["id"])
    assert schedule.created_by_id == editor.pk
    url = f"/api/schedules/{schedule.pk}/generate/"
    bounds = {"start": "2026-11-01", "end": "2026-11-30"}
    assert viewer_client.post(url, bounds).status_code == 403
    assert editor_client.post(url, bounds).status_code == 200
    assert editor_client.post(url, bounds).data["created_or_adopted"] == []
    schedule.created_by = None
    schedule.save()
    assert (
        editor_client.patch(f"/api/schedules/{schedule.pk}/", {"enabled": True}).status_code == 200
    )
    schedule.refresh_from_db()
    assert schedule.created_by_id == editor.pk


def test_notifications_only_recipients_deduplicate_and_recheck_classification(
    occurrence, editor, viewer, viewer_client, editor_client
):
    Assignment.objects.create(user=viewer, role="photographer", occurrence=occurrence)
    occurrence.starts_at = timezone.now() + timedelta(hours=12)
    occurrence.save()
    assert reminders() == 2 and reminders() == 0
    visible = viewer_client.get("/api/notifications/")
    assert visible.data["count"] == 1
    item = visible.data["results"][0]
    assert (
        viewer_client.post(f"/api/notifications/{item['id']}/read/", {}, format="json").status_code
        == 200
    )
    assert editor_client.post(f"/api/notifications/{item['id']}/read/", {}).status_code == 404
    occurrence.project.is_sensitive = True
    occurrence.project.save()
    assert viewer_client.get("/api/notifications/").data["count"] == 0
    assert viewer_client.post(f"/api/notifications/{item['id']}/read/", {}).status_code == 404


def test_overdue_deadlines_and_closed_skipped_suppression(occurrence, project):
    occurrence.deadline = timezone.now() - timedelta(hours=1)
    occurrence.starts_at = timezone.now() - timedelta(days=1)
    occurrence.save()
    project.deadline = timezone.now() - timedelta(hours=1)
    project.save()
    assert reminders() == 2
    assert set(Notification.objects.values_list("kind", flat=True)) == {"overdue"}
    Notification.objects.all().delete()  # Disposable test records only.
    occurrence.state = "skipped"
    occurrence.save()
    project.production_status = "ready"
    project.save()
    assert reminders() == 0


def test_project_deadline_upcoming_reminder(project):
    project.deadline = timezone.now() + timedelta(hours=6)
    project.save()
    assert reminders() == 1 and Notification.objects.get().kind == "reminder"


def test_previous_references_reuse_assets_and_hide_private_links(
    occurrence, later_occurrence, asset, private_asset, editor_client, viewer_client
):
    occurrence.assets.add(asset, private_asset)
    later_occurrence.previous_occurrence = occurrence
    later_occurrence.save()
    tag = Tag.objects.create(name="Intro")
    asset.tags.add(tag)
    response = viewer_client.get(f"/api/occurrences/{later_occurrence.pk}/references/")
    assert (
        response.data["count"] == 1
        and response.data["results"][0]["tag_labels"][0]["name"] == "Intro"
    )
    url = f"/api/occurrences/{later_occurrence.pk}/carry/"
    assert viewer_client.post(url, {"asset_ids": [asset.pk]}, format="json").status_code == 403
    assert (
        editor_client.post(url, {"asset_ids": [private_asset.pk]}, format="json").status_code == 400
    )
    assert editor_client.post(url, {"asset_ids": [asset.pk]}, format="json").status_code == 200
    assert later_occurrence.assets.get().pk == asset.pk and occurrence.assets.count() == 2


def captured(asset, occurrence):
    asset.capture_date = occurrence.starts_at
    asset.save()


def test_capture_suggestions_require_explicit_accept_and_are_idempotent(
    occurrence, asset, viewer_client, editor_client
):
    captured(asset, occurrence)
    assert capture_links() == 1 and capture_links() == 0
    assert not occurrence.assets.exists()
    link = CaptureLink.objects.get()
    assert viewer_client.post(f"/api/capture-links/{link.pk}/accept/", {}).status_code == 403
    assert editor_client.post(f"/api/capture-links/{link.pk}/accept/", {}).status_code == 200
    assert editor_client.post(f"/api/capture-links/{link.pk}/accept/", {}).status_code == 200
    assert occurrence.assets.get().pk == asset.pk


def test_opt_in_auto_link_and_ambiguous_day_is_not_auto_linked(occurrence, asset, editor):
    captured(asset, occurrence)
    occurrence.auto_link_capture = True
    occurrence.save()
    competing = Occurrence.objects.create(
        project=occurrence.project,
        title="Other event",
        starts_at=occurrence.starts_at + timedelta(minutes=1),
        created_by=editor,
    )
    capture_links()
    assert not occurrence.assets.exists()
    competing.state = "skipped"
    competing.save()
    capture_links()
    assert occurrence.assets.get().pk == asset.pk


def test_hidden_asset_or_inactive_owner_not_discovered(
    occurrence, private_asset, editor, viewer_client
):
    captured(private_asset, occurrence)
    assert capture_links() == 0
    CaptureLink.objects.create(occurrence=occurrence, asset=private_asset)
    assert viewer_client.get("/api/capture-links/").data["count"] == 0
    editor.is_active = False
    editor.save()
    assert capture_links() == 0


def test_dismissed_capture_reference_does_not_reappear(occurrence, asset, editor_client):
    captured(asset, occurrence)
    capture_links()
    link = CaptureLink.objects.get()
    assert editor_client.post(f"/api/capture-links/{link.pk}/dismiss/", {}).status_code == 200
    capture_links()
    link.refresh_from_db()
    assert link.status == "dismissed" and not occurrence.assets.exists()


def test_task_sweeps_without_network_broker(schedule):
    with patch(
        "apps.projects.tasks.timezone.now",
        return_value=datetime(2026, 11, 5, 10, tzinfo=ZoneInfo("Africa/Cairo")),
    ):
        assert automation_tick()["notifications"] >= 1
    assert GeneratedOccurrence.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_generation_produces_one_slot(schedule, editor):
    barrier = Barrier(2)

    def run():
        try:
            actor = User.objects.get(pk=editor.pk)
            barrier.wait(timeout=10)
            return generate(
                schedule_id=schedule.pk, start=date(2026, 11, 6), end=date(2026, 11, 6), actor=actor
            )
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run) for _ in range(2)]
        assert sum(len(future.result(timeout=20)) for future in futures) == 1
    assert GeneratedOccurrence.objects.count() == Occurrence.objects.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.memory_worker
def test_real_celery_worker_generates_occurrences(schedule):
    import time

    from celery.contrib.testing.worker import start_worker

    from config.celery import app

    schedule.start_date = timezone.localdate()
    schedule.frequency = "custom"
    schedule.day_of_week = None
    schedule.save()
    with (
        patch.dict(app.conf.changes, {"broker_url": "memory://"}),
        patch.object(app, "_pool", None),
        patch.object(app.amqp, "_producer_pool", None),
        patch.object(automation_tick, "track_started", False),
    ):
        with start_worker(app, pool="solo", perform_ping_check=False, shutdown_timeout=10):
            automation_tick.apply_async(ignore_result=True)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline and not GeneratedOccurrence.objects.exists():
                time.sleep(0.1)
            assert GeneratedOccurrence.objects.exists()
