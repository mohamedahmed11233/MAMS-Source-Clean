from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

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
def test_create_projects_of_each_type(editor_client, editor, kind):
    result = editor_client.post("/api/projects/", {"name": "مشروع جديد", "project_type": kind})
    assert result.status_code == 201, result.data
    assert result.json()["created_by"] == editor.pk
    assert not Occurrence.objects.exists() and not RecurringSchedule.objects.exists()


@pytest.mark.parametrize("kind", ["recurring_occasion", "ongoing", "one_time"])
def test_dated_folders_without_a_schedule(editor_client, editor, kind):
    project = Project.objects.create(name="WF-TEST project", project_type=kind, created_by=editor)
    saved = []
    for day in (6, 8, 7):
        response = editor_client.post(
            "/api/occurrences/",
            {
                "project": project.pk,
                "title": f"WF-TEST folder {day}",
                "starts_at": f"2026-12-{day:02d}T00:00:00+02:00",
            },
        )
        assert response.status_code == 201, response.data
        assert response.data["has_delivery"] is False
        saved.append(response.data["id"])
    listing = editor_client.get("/api/occurrences/", {"project": project.pk})
    assert [folder["id"] for folder in listing.data["results"]] == [saved[1], saved[2], saved[0]]
    assert not RecurringSchedule.objects.filter(project=project).exists()


def test_project_archive_is_not_deletion(editor_client, project, asset):
    project.assets.add(asset)
    result = editor_client.patch(f"/api/projects/{project.pk}/", {"status": "archived"})
    assert result.status_code == 200
    assert Project.objects.filter(pk=project.pk).exists()
    assert project.assets.filter(pk=asset.pk).exists()
    assert editor_client.delete(f"/api/projects/{project.pk}/").status_code == 204
    assert Project.all_objects.get(pk=project.pk).deleted_at is not None


def test_create_occurrence_visitors_schedule_and_references(editor_client, recurring, asset):
    response = editor_client.post(
        "/api/occurrences/",
        {
            "project": recurring.pk,
            "title": "زيارة",
            "starts_at": "2026-11-27T10:00:00+02:00",
            "asset_ids": [asset.pk],
            "final_asset_id": asset.pk,
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    occurrence = response.json()
    assert occurrence["assets"] == [asset.pk] and occurrence["final_asset"] == asset.pk
    assert occurrence["state"] == "planned"
    visitor = editor_client.post(
        "/api/visitors/",
        {
            "occurrence": occurrence["id"],
            "name": "أحمد",
            "rank": "لواء",
            "organization": "وحدة",
            "classification": "internal",
        },
    )
    assert visitor.status_code == 201, visitor.data
    result = editor_client.post(
        "/api/schedules/",
        {
            "project": recurring.pk,
            "frequency": "weekly",
            "day_of_week": 4,
            "start_date": "2026-11-27",
        },
    )
    assert result.status_code == 201, result.data
    assert Occurrence.objects.count() == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"frequency": "monthly"},
        {"interval": 0},
        {"timezone": "Wrong/Timezone"},
        {"frequency": "weekly", "day_of_week": 8},
    ],
)
def test_api_schedule_validation(editor_client, recurring, payload):
    result = editor_client.post(
        "/api/schedules/",
        {"project": recurring.pk, "frequency": "custom", "start_date": "2026-11-27", **payload},
    )
    assert result.status_code == 400
    assert not RecurringSchedule.objects.exists()


def test_version_numbering_and_provenance_are_server_controlled(
    editor_client, project, asset, editor
):
    for expected in [1, 2]:
        result = editor_client.post(
            "/api/versions/",
            {
                "project": project.pk,
                "changelog": "New edit",
                "asset_ids": [asset.pk],
                "output_asset_id": asset.pk,
            },
            format="json",
        )
        assert result.status_code == 201, result.data
        assert result.json()["number"] == expected and result.json()["created_by"] == editor.pk
    assert result.json()["approval_status"] == "pending" and result.json()["submitted_at"] is None
    assert "delivery_status" not in result.json()  # Delivery remains a separate explicit record.
    assert (
        editor_client.post("/api/versions/", {"project": project.pk, "number": 42}).status_code
        == 400
    )
    assert (
        editor_client.post(
            "/api/versions/", {"project": project.pk, "created_by": editor.pk}
        ).status_code
        == 400
    )
    assert (
        editor_client.post(
            "/api/versions/", {"project": project.pk, "approval_status": "approved"}
        ).status_code
        == 400
    )


def test_cross_project_version_rejected_atomically(editor_client, project, occurrence, asset):
    result = editor_client.post(
        "/api/versions/",
        {"project": project.pk, "occurrence": occurrence.pk, "asset_ids": [asset.pk]},
        format="json",
    )
    assert result.status_code == 400
    assert not ProjectVersion.objects.exists()
    assert not asset.versions.exists()


def test_assignments_and_assignee_directory(editor_client, project, editor, viewer_client):
    result = editor_client.post(
        "/api/assignments/", {"project": project.pk, "user": editor.pk, "role": "photographer"}
    )
    assert result.status_code == 201, result.data
    assert (
        editor_client.post("/api/assignments/", {"user": editor.pk, "role": "editor"}).status_code
        == 400
    )
    listing = editor_client.get("/api/assignees/").json()
    assert listing["count"] >= 1
    assert set(listing["results"][0]) == {"id", "username", "first_name", "last_name"}
    assert viewer_client.get("/api/assignees/").status_code == 403


@pytest.mark.parametrize(
    "endpoint", ["projects", "occurrences", "versions", "schedules", "visitors", "assignments"]
)
def test_anonymous_and_viewer_write_denials(viewer_client, endpoint):
    assert APIClient().get(f"/api/{endpoint}/").status_code == 403
    assert viewer_client.get(f"/api/{endpoint}/").status_code == 200
    assert viewer_client.post(f"/api/{endpoint}/", {}, format="json").status_code == 403


def test_sensitive_children_hidden_in_list_detail_and_relationship_input(
    editor_client, admin_client, private_project, administrator, project
):
    occurrence = Occurrence.objects.create(
        project=private_project,
        title="Restricted visit",
        starts_at=timezone.now(),
        created_by=administrator,
    )
    version = create_version(
        data={"project": private_project, "occurrence": occurrence}, actor=administrator
    )
    visitor = Visitor.objects.create(
        occurrence=occurrence, name="Restricted visitor", classification="external"
    )
    assignment = Assignment.objects.create(occurrence=occurrence, user=administrator, role="editor")
    schedule = RecurringSchedule.objects.create(
        project=private_project, frequency="custom", start_date="2026-11-27"
    )
    for endpoint, record in [
        ("projects", private_project),
        ("occurrences", occurrence),
        ("versions", version),
        ("visitors", visitor),
        ("assignments", assignment),
        ("schedules", schedule),
    ]:
        listing = editor_client.get(f"/api/{endpoint}/").json()
        assert record.pk not in [item["id"] for item in listing["results"]]
        assert editor_client.get(f"/api/{endpoint}/{record.pk}/").status_code == 404
        assert admin_client.get(f"/api/{endpoint}/{record.pk}/").status_code == 200
    result = editor_client.post(
        "/api/visitors/",
        {"occurrence": occurrence.pk, "name": "Intruder", "classification": "internal"},
    )
    assert result.status_code == 400
    assert "Restricted" not in str(result.json())
    result = editor_client.post(
        "/api/versions/", {"project": private_project.pk, "occurrence": occurrence.pk}
    )
    assert result.status_code == 400
    assert editor_client.get(f"/api/occurrences/?project={private_project.pk}").json()["count"] == 0


def test_sensitive_asset_refs_filtered_and_preserved(
    editor_client, admin_client, project, asset, private_asset
):
    project.assets.add(asset, private_asset)
    response = editor_client.get(f"/api/projects/{project.pk}/").json()
    assert response["assets"] == [asset.pk]
    assert "restricted" not in str(response)
    assert (
        editor_client.patch(
            f"/api/projects/{project.pk}/",
            {"asset_ids": []},
            format="json",
            HTTP_IF_MATCH=response["asset_links_revision"],
        ).status_code
        == 200
    )
    assert project.assets.filter(pk=private_asset.pk).exists()
    assert not project.assets.filter(pk=asset.pk).exists()
    response = editor_client.get(f"/api/projects/{project.pk}/").json()
    assert (
        editor_client.patch(
            f"/api/projects/{project.pk}/",
            {"asset_ids": [private_asset.pk]},
            format="json",
            HTTP_IF_MATCH=response["asset_links_revision"],
        ).status_code
        == 400
    )
    assert admin_client.get(f"/api/projects/{project.pk}/").json()["assets"] == [private_asset.pk]


def test_restricted_output_not_leaked_or_overwritten(
    editor_client, recurring, occurrence, private_asset
):
    occurrence.final_asset = private_asset
    occurrence.save()
    assert editor_client.get(f"/api/occurrences/{occurrence.pk}/").json()["final_asset"] is None
    assert (
        editor_client.patch(
            f"/api/occurrences/{occurrence.pk}/", {"final_asset_id": None}, format="json"
        ).status_code
        == 403
    )
    occurrence.refresh_from_db()
    assert occurrence.final_asset_id == private_asset.pk


def test_invalid_model_values_return_api_400_not_500(editor_client):
    assert (
        editor_client.post("/api/projects/", {"name": "   ", "project_type": "ongoing"}).status_code
        == 400
    )
    assert (
        editor_client.post("/api/projects/", {"name": "Bad", "project_type": "wrong"}).status_code
        == 400
    )


def test_exact_parent_filters_and_malformed_ids(editor_client, occurrence, project):
    assert (
        editor_client.get(f"/api/occurrences/?project={occurrence.project_id}").json()["count"] == 1
    )
    assert editor_client.get(f"/api/occurrences/?project={project.pk}").json()["count"] == 0
    assert editor_client.get("/api/occurrences/?project=not-a-number").status_code == 400


def test_parent_identity_and_following_reference_validation(
    editor_client, occurrence, later_occurrence, project
):
    assert (
        editor_client.patch(
            f"/api/occurrences/{occurrence.pk}/", {"project": project.pk}
        ).status_code
        == 400
    )
    later_occurrence.previous_occurrence = occurrence
    later_occurrence.save()
    future = later_occurrence.starts_at + timedelta(days=1)
    result = editor_client.patch(
        f"/api/occurrences/{occurrence.pk}/", {"starts_at": future.isoformat()}
    )
    assert result.status_code == 400


def test_bounded_relation_queries(editor_client, project, asset, django_assert_num_queries):
    project.assets.add(asset)
    for index in range(6):
        other = Project.objects.create(
            name=f"Project {index}", project_type="ongoing", created_by=project.created_by
        )
        other.assets.add(asset)
    # Count, parent rows and prefetched linked assets: no query per asset/project.
    with django_assert_num_queries(6):
        result = editor_client.get("/api/projects/")
    assert result.status_code == 200


def test_project_pagination(editor_client, editor, project):
    Project.objects.bulk_create(
        [
            Project(name=f"Page project {index}", project_type="one_time", created_by=editor)
            for index in range(55)
        ]
    )
    first = editor_client.get("/api/projects/").json()
    second = editor_client.get("/api/projects/?page=2").json()
    assert first["count"] == second["count"] == 56
    assert len(first["results"]) == 50 and len(second["results"]) == 6
    assert not {item["id"] for item in first["results"]} & {
        item["id"] for item in second["results"]
    }


def test_core_mutations_require_session_csrf(editor):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(editor)
    data = {"name": "CSRF checked project", "project_type": "ongoing"}
    assert client.post("/api/projects/", data).status_code == 403
    token = client.get("/api/auth/session/").json()["csrfToken"]
    assert client.post("/api/projects/", data, HTTP_X_CSRFTOKEN=token).status_code == 201


def test_core_admin_inspection_does_not_allow_mutations(administrator, editor, project):
    client = APIClient()
    client.force_login(administrator)
    assert client.get("/admin/projects/project/").status_code == 200
    assert (
        client.post(f"/admin/projects/project/{project.pk}/change/", {"name": "bad"}).status_code
        == 403
    )
    client.force_login(editor)
    assert client.get("/admin/projects/project/").status_code == 302


def test_options_does_not_disclose_hidden_objects(editor_client, private_project, private_asset):
    result = editor_client.options("/api/versions/")
    assert result.status_code == 200
    assert "Restricted project" not in str(result.json())
    assert "restricted-source" not in str(result.json())
