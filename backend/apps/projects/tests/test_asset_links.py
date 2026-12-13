from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from time import monotonic, sleep

import pytest
from django.db import connection, connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assets.models import Asset
from apps.projects.models import Occurrence, Project
from apps.security.models import AccessPolicy, ObjectGrant


def create_scope(actor, scope):
    project = Project.objects.create(
        name="WF-TEST مشروع الربط",
        project_type="recurring_occasion" if scope == "occurrences" else "ongoing",
        created_by=actor,
    )
    if scope == "occurrences":
        return Occurrence.objects.create(
            project=project, title="WF-TEST المناسبة", starts_at=timezone.now(), created_by=actor
        )
    return project


def create_asset(actor, name, *, sensitive=False):
    return Asset.objects.create(
        original_filename=f"WF-TEST {name}.jpg",
        media_type="image",
        uploaded_by=actor,
        is_sensitive=sensitive,
    )


@pytest.mark.django_db
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
def test_additive_link_preserves_existing_and_hidden_links(
    scope, editor, editor_client, viewer_client
):
    target = create_scope(editor, scope)
    prior = create_asset(editor, "سابق")
    hidden = create_asset(editor, "مقيّد", sensitive=True)
    new = create_asset(editor, "جديد")
    target.assets.add(prior, hidden)
    url = f"/api/{scope}/{target.pk}/link-assets/"

    assert viewer_client.post(url, {"asset_ids": [new.pk]}, format="json").status_code == 403
    denied = editor_client.post(url, {"asset_ids": [new.pk, hidden.pk]}, format="json")
    assert denied.status_code == 400
    assert set(target.assets.values_list("pk", flat=True)) == {prior.pk, hidden.pk}
    for _ in range(2):
        response = editor_client.post(url, {"asset_ids": [new.pk, new.pk]}, format="json")
        assert response.status_code == 200 and response.json() == {"linked": [new.pk]}
    assert set(target.assets.values_list("pk", flat=True)) == {prior.pk, hidden.pk, new.pk}


@pytest.mark.django_db
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
def test_media_actions_require_edit_access_to_target(
    scope, editor, editor_client, admin_client, viewer_client
):
    target = create_scope(editor, scope)
    project = target.project if scope == "occurrences" else target
    policy = AccessPolicy.objects.create(
        resource="projects.project", object_id=project.pk, restricted=True
    )
    ObjectGrant.objects.create(policy=policy, user=editor, can_view=True)
    source = create_asset(editor, "أصل")
    other = create_asset(editor, "إضافة")
    target.assets.add(source)
    url = f"/api/{scope}/{target.pk}/"
    view = editor_client.get(url)
    assert view.status_code == 200
    assert view.json()["can_edit_assets"] is False
    assert view.json()["asset_links_revision"] is None
    assert (
        editor_client.post(
            f"{url}link-assets/", {"asset_ids": [other.pk]}, format="json"
        ).status_code
        == 404
    )
    unlink = f"{url}asset-links/{source.pk}/"
    assert editor_client.delete(unlink).status_code == 404
    assert viewer_client.delete(unlink).status_code == 403
    assert editor_client.patch(url, {"asset_ids": []}, format="json").status_code == 404
    assert list(target.assets.values_list("pk", flat=True)) == [source.pk]
    assert admin_client.get(url).json()["can_edit_assets"] is True
    assert admin_client.delete(unlink).status_code == 204


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
def test_concurrent_additions_keep_both_assets(editor, scope):
    target = create_scope(editor, scope)
    ids = [create_asset(editor, name).pk for name in ("أ", "ب")]
    barrier = Barrier(2, timeout=10)

    def link(asset_id):
        try:
            client = APIClient()
            client.force_authenticate(editor)
            barrier.wait()
            return client.post(
                f"/api/{scope}/{target.pk}/link-assets/",
                {"asset_ids": [asset_id]},
                format="json",
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(link, ids)) == [200, 200]
    assert set(target.assets.values_list("pk", flat=True)) == set(ids)


@pytest.mark.django_db
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
def test_replace_requires_current_visible_revision_and_preserves_hidden(
    scope, editor, editor_client
):
    target = create_scope(editor, scope)
    old, new, extra = [create_asset(editor, name) for name in ("سابق", "جديد", "إضافي")]
    hidden = create_asset(editor, "مقيّد", sensitive=True)
    target.assets.add(old)
    url = f"/api/{scope}/{target.pk}/"
    details = editor_client.get(url).json()
    assert details["can_edit_assets"] is True
    original = details["asset_links_revision"]
    target.assets.add(hidden)
    details = editor_client.get(url).json()
    assert details["assets"] == [old.pk]
    assert details["asset_links_revision"] == original

    for header in ({}, {"HTTP_IF_MATCH": "*"}):
        assert (
            editor_client.patch(url, {"asset_ids": []}, format="json", **header).status_code == 412
        )
    replaced = editor_client.patch(
        url, {"asset_ids": [new.pk]}, format="json", HTTP_IF_MATCH=original
    )
    assert replaced.status_code == 200
    assert replaced.json()["assets"] == [new.pk]
    assert set(target.assets.values_list("pk", flat=True)) == {new.pk, hidden.pk}

    added = editor_client.post(f"{url}link-assets/", {"asset_ids": [extra.pk]}, format="json")
    assert added.status_code == 200
    rejected = editor_client.patch(
        url,
        {"asset_ids": [new.pk]},
        format="json",
        HTTP_IF_MATCH=replaced.json()["asset_links_revision"],
    )
    assert rejected.status_code == 412
    assert set(rejected.json()) == {"detail"}
    assert set(target.assets.values_list("pk", flat=True)) == {new.pk, extra.pk, hidden.pk}
    field = "name" if scope == "projects" else "title"
    assert editor_client.patch(url, {field: "WF-TEST تعديل"}, format="json").status_code == 200
    current = editor_client.get(url).json()["asset_links_revision"]
    cleared = editor_client.patch(url, {"asset_ids": []}, format="json", HTTP_IF_MATCH=current)
    assert cleared.status_code == 200
    assert cleared.json()["assets"] == []
    assert set(target.assets.values_list("pk", flat=True)) == {hidden.pk}


@pytest.mark.django_db
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
def test_unlink_removes_only_the_visible_requested_relation(scope, editor, editor_client):
    target = create_scope(editor, scope)
    other_target = create_scope(editor, scope)
    remove, keep, unrelated = [create_asset(editor, name) for name in ("إلغاء", "إبقاء", "مستقل")]
    hidden = create_asset(editor, "مقيّد", sensitive=True)
    target.assets.add(remove, keep, hidden)
    other_target.assets.add(remove)
    url = f"/api/{scope}/{target.pk}/asset-links/"
    concealed = editor_client.delete(f"{url}{hidden.pk}/")
    unlinked = editor_client.delete(f"{url}{unrelated.pk}/")
    assert concealed.status_code == unlinked.status_code == 404
    assert concealed.json() == unlinked.json()
    assert editor_client.delete(f"{url}{remove.pk}/").status_code == 204
    assert Asset.objects.filter(pk=remove.pk).exists()
    assert other_target.assets.filter(pk=remove.pk).exists()
    assert set(target.assets.values_list("pk", flat=True)) == {keep.pk, hidden.pk}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("scope", ["projects", "occurrences"])
@pytest.mark.parametrize("ordering", ["add_replace", "replace_add", "add_unlink"])
def test_competing_writes_serialize_on_the_target(scope, ordering, editor, editor_client):
    if connection.vendor != "postgresql":
        pytest.skip("This regression test observes a PostgreSQL lock wait.")
    target = create_scope(editor, scope)
    old, added = [create_asset(editor, name) for name in ("سابق", "إضافة متزامنة")]
    hidden = create_asset(editor, "مقيّد", sensitive=True)
    target.assets.add(old, hidden)
    url = f"/api/{scope}/{target.pk}/"
    revision = editor_client.get(url).json()["asset_links_revision"]
    pids = Queue()

    def send(client, action):
        if action == "add":
            return client.post(f"{url}link-assets/", {"asset_ids": [added.pk]}, format="json")
        if action == "unlink":
            return client.delete(f"{url}asset-links/{old.pk}/")
        return client.patch(url, {"asset_ids": [old.pk]}, format="json", HTTP_IF_MATCH=revision)

    def competing_write(action):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                pids.put(cursor.fetchone()[0])
            client = APIClient()
            client.force_authenticate(editor)
            return send(client, action).status_code
        finally:
            connections.close_all()

    first, second = ordering.split("_")
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            assert send(editor_client, first).status_code == 200
            competing = pool.submit(competing_write, second)
            pid = pids.get(timeout=10)
            deadline = monotonic() + 10
            while monotonic() < deadline:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_stat_clear_snapshot()")
                    cursor.execute(
                        "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [pid]
                    )
                    if cursor.fetchone() == ("Lock",):
                        break
                sleep(0.03)
            else:
                pytest.fail("The competing API request never waited on a database lock.")
        assert competing.result(timeout=10) == {"add": 200, "replace": 412, "unlink": 204}[second]
    visible = {added.pk} if second == "unlink" else {old.pk, added.pk}
    assert set(editor_client.get(url).json()["assets"]) == visible
    assert set(target.assets.values_list("pk", flat=True)) == visible | {hidden.pk}
