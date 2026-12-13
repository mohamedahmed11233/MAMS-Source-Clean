from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.assets.models import Asset
from apps.projects.models import Occurrence, ProjectVersion
from apps.security.models import AccessPolicy, ObjectGrant

pytestmark = pytest.mark.django_db


def make_asset(editor, name, **fields):
    return Asset.objects.create(
        original_filename=f"WF-TEST {name}",
        uploaded_by=editor,
        media_type=fields.pop("media_type", "image"),
        **fields,
    )


def test_scope_and_counts_guard_direct_membership(
    editor, occurrence, later_occurrence, viewer_client, admin_client, recurring
):
    photo = make_asset(editor, "morning.jpg", processing_status="pending")
    video = make_asset(editor, "video.mp4", media_type="video", processing_status="processing")
    audio = make_asset(editor, "audio.wav", media_type="audio", processing_status="failed")
    edit = make_asset(
        editor, "edit.psd", media_type="project_file", processing_status="queue_failed"
    )
    private = make_asset(editor, "private.jpg", is_sensitive=True)
    recycled = make_asset(editor, "removed.jpg")
    Asset.objects.filter(pk=recycled.pk).update(deleted_at=timezone.now())
    unlinked = make_asset(editor, "unlinked.jpg")
    recurring.assets.add(unlinked)
    later_occurrence.assets.add(unlinked, photo)
    ProjectVersion.objects.create(
        project=recurring, occurrence=occurrence, number=1, created_by=editor, output_asset=unlinked
    )
    occurrence.final_asset = unlinked
    occurrence.save()
    occurrence.assets.add(photo, video, audio, edit, private, recycled)
    query = {"occurrence": occurrence.id, "project": recurring.id}
    response = viewer_client.get("/api/assets/", query)
    assert response.status_code == 200
    assert {item["id"] for item in response.data["results"]} == {
        photo.pk,
        video.pk,
        audio.pk,
        edit.pk,
    }
    assert (
        viewer_client.get("/api/assets/", query | {"q": "morning", "media_type": "image"}).data[
            "count"
        ]
        == 1
    )
    assert viewer_client.get(
        f"/api/occurrences/{occurrence.id}/asset-counts/", {"q": "morning", "media_type": "image"}
    ).json() == dict(
        total=4, images=1, videos=1, audio=1, project_files=1, processing=2, failed=2, restricted=0
    )
    counts = admin_client.get(f"/api/occurrences/{occurrence.id}/asset-counts/").json()
    assert counts["total"] == 5 and counts["restricted"] == 1
    summary = viewer_client.get("/api/occurrences/", {"project": recurring.id, "summary": 1}).data
    assert [(item["id"], item["asset_count"]) for item in summary["results"]] == [
        (later_occurrence.id, 2),
        (occurrence.id, 4),
    ]
    header = viewer_client.get(f"/api/occurrences/{occurrence.id}/", {"summary": 1}).json()
    assert header["asset_count"] == 4 and header["final_asset"] == unlinked.id
    assert "assets" not in header and header["can_edit_assets"] is False


def test_folder_scope_fails_closed(editor, viewer, viewer_client, private_project, project):
    occurrence = Occurrence.objects.create(
        project=private_project,
        title="WF-TEST private",
        starts_at=timezone.now(),
        created_by=editor,
    )
    urls = [
        ("/api/assets/", {"occurrence": occurrence.id}),
        (f"/api/occurrences/{occurrence.id}/asset-counts/", {}),
        (f"/api/occurrences/{occurrence.id}/", {"summary": 1}),
    ]
    for url, params in urls:
        assert viewer_client.get(url, params).status_code == 404
    policy = AccessPolicy.objects.create(
        resource="projects.project", object_id=private_project.id, restricted=True
    )
    ObjectGrant.objects.create(policy=policy, user=viewer, can_view=True)
    for url, params in urls:
        assert viewer_client.get(url, params).status_code == 200
        assert viewer_client.get(url, params | {"project": project.id}).status_code == 404
    assert viewer_client.get("/api/assets/", {"occurrence": "oops"}).status_code == 400
    occurrence.deleted_at = timezone.now()
    occurrence.save()
    for url, params in urls:
        assert viewer_client.get(url, params).status_code == 404
    occurrence.deleted_at = None
    occurrence.save()
    private_project.deleted_at = timezone.now()
    private_project.save()
    for url, params in urls:
        assert viewer_client.get(url, params).status_code == 404


@pytest.mark.parametrize("role", ["admin_client", "editor_client", "viewer_client"])
def test_folder_paging_and_query_budget(request, role, editor, occurrence, later_occurrence):
    client = request.getfixturevalue(role)
    instant = timezone.now() - timedelta(days=1)

    def append(start, stop):
        assets = Asset.objects.bulk_create(
            [
                Asset(
                    original_filename=f"WF-TEST photo {n:04}.jpg",
                    uploaded_by=editor,
                    media_type="image",
                )
                for n in range(start, stop)
            ],
            batch_size=300,
        )
        Asset.objects.filter(pk__in=[asset.pk for asset in assets]).update(created_at=instant)
        occurrence.assets.add(*assets)
        return assets

    def measure():
        out = []
        for url, params, limit in [
            (
                "/api/assets/",
                {"occurrence": occurrence.id, "page_size": 48},
                8 if role == "admin_client" else 10,
            ),
            (
                f"/api/occurrences/{occurrence.id}/asset-counts/",
                {},
                5 if role == "admin_client" else 7,
            ),
            (
                "/api/occurrences/",
                {"project": occurrence.project_id, "summary": 1},
                5 if role == "admin_client" else 7,
            ),
        ]:
            with CaptureQueriesContext(connection) as calls:
                assert client.get(url, params).status_code == 200
            assert len(calls) <= limit, (url, len(calls), limit)
            out.append(len(calls))
        return out

    first = append(0, 300)
    before = measure()
    append(300, 2000)
    assert measure() == before
    query = {"occurrence": occurrence.id, "ordering": "oldest"}
    assert len(client.get("/api/assets/", query).data["results"]) == 24
    assert len(client.get("/api/assets/").data["results"]) == 50
    assert client.get("/api/assets/", query | {"page": 2}).data["results"][0]["id"] == first[24].id
    assert len(client.get("/api/assets/", query | {"page_size": 100}).data["results"]) == 100
    assert client.get("/api/assets/", query | {"page_size": 101}).status_code == 400
