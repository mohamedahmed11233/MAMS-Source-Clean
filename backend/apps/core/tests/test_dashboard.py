from copy import deepcopy

import pytest
from rest_framework.test import APIClient

from apps.assets.models import Asset
from apps.core.dashboard import DEFAULTS
from apps.core.models import DashboardLayout
from apps.projects.models import Project
from apps.users.models import User

pytestmark = pytest.mark.django_db


def client(role="administrator"):
    actor = User.objects.create_user(username=role, role=role)
    api = APIClient()
    api.force_authenticate(actor)
    return api, actor


def test_defaults_and_admin_persistence_with_revision_conflicts():
    api, _ = client()
    initial = api.get("/api/dashboard-layout/")
    assert initial.status_code == 200
    assert initial.data["revision"] == 0
    assert not DashboardLayout.objects.exists()
    values = deepcopy(DEFAULTS)
    values["quick_title"] = "مكتبة القسم"
    saved = api.put(
        "/api/dashboard-layout/", {"expected_revision": 0, "settings": values}, format="json"
    )
    assert saved.status_code == 200
    assert saved.data["revision"] == 1
    assert api.get("/api/dashboard-layout/").data["settings"]["quick_title"] == "مكتبة القسم"
    stale = api.put(
        "/api/dashboard-layout/", {"expected_revision": 0, "settings": DEFAULTS}, format="json"
    )
    assert stale.status_code == 409
    assert DashboardLayout.objects.get().settings["quick_title"] == "مكتبة القسم"


@pytest.mark.parametrize("role", ["editor", "viewer"])
def test_non_admin_reads_but_cannot_write(role):
    api, _ = client(role)
    assert api.get("/api/dashboard-layout/").status_code == 200
    assert (
        api.put(
            "/api/dashboard-layout/", {"expected_revision": 0, "settings": DEFAULTS}, format="json"
        ).status_code
        == 403
    )
    assert not DashboardLayout.objects.exists()


def test_anonymous_cannot_read_configuration():
    assert APIClient().get("/api/dashboard-layout/").status_code in (401, 403)


def test_selected_project_comment_and_cover_persist_without_changing_production():
    api, actor = client()
    project = Project.objects.create(
        name="Visible project", project_type="ongoing", created_by=actor
    )
    image = Asset.objects.create(
        original_filename="cover.jpg", media_type="image", uploaded_by=actor
    )
    values = deepcopy(DEFAULTS)
    values["project_mode"] = "selected"
    values["projects"] = [
        {"project": project.pk, "note": "Presentation note", "image_asset": image.pk}
    ]
    response = api.put(
        "/api/dashboard-layout/",
        {"expected_revision": 0, "settings": values},
        format="json",
    )
    assert response.status_code == 200
    result = api.get("/api/dashboard-layout/").data
    assert result["settings"]["projects"] == values["projects"]
    assert result["projects"][0]["name"] == project.name
    assert result["images"][0]["id"] == image.pk
    project.refresh_from_db()
    assert project.production_status == "planned"


def test_configuration_filters_restricted_projects_and_images():
    api, actor = client("viewer")
    project = Project.objects.create(
        name="Hidden", project_type="ongoing", is_sensitive=True, created_by=actor
    )
    image = Asset.objects.create(
        original_filename="hidden.jpg", media_type="image", uploaded_by=actor, is_sensitive=True
    )
    values = deepcopy(DEFAULTS)
    values["project_mode"] = "selected"
    values["projects"] = [
        {"project": project.pk, "note": "hidden comment", "image_asset": image.pk}
    ]
    values["shortcuts"][0]["image_asset"] = image.pk
    values["shortcuts"].append(
        {"to": "/security", "title": "Admin", "subtitle": "", "image_asset": None}
    )
    DashboardLayout.objects.create(settings=values)
    response = api.get("/api/dashboard-layout/")
    assert response.data["projects"] == []
    assert response.data["settings"]["projects"] == []
    assert response.data["images"] == []
    assert response.data["settings"]["shortcuts"][0]["image_asset"] is None
    assert "/security" not in [item["to"] for item in response.data["settings"]["shortcuts"]]
    assert "hidden comment" not in str(response.data)


@pytest.mark.parametrize(
    "case",
    [
        "external_link",
        "long_title",
        "bad_project",
        "duplicate_project",
        "unknown_field",
        "bad_image",
    ],
)
def test_input_validation(case):
    api, actor = client()
    values = deepcopy(DEFAULTS)
    if case == "external_link":
        values["shortcuts"][0]["to"] = "https://example.com"
    elif case == "long_title":
        values["quick_title"] = "x" * 101
    elif case == "bad_project":
        values["projects"] = [{"project": 999999, "note": "", "image_asset": None}]
    elif case == "duplicate_project":
        project = Project.objects.create(name="Project", project_type="ongoing", created_by=actor)
        values["projects"] = [{"project": project.pk, "note": "", "image_asset": None}] * 2
    elif case == "unknown_field":
        values["unsupported"] = True
    else:
        values["shortcuts"][0]["image_asset"] = 999999
    assert (
        api.put(
            "/api/dashboard-layout/", {"expected_revision": 0, "settings": values}, format="json"
        ).status_code
        == 400
    )
    assert not DashboardLayout.objects.exists()


def test_entrance_media_order_persistence_and_sensitive_visibility():
    api, actor = client()
    image = Asset.objects.create(original_filename="intro.jpg", media_type="image", uploaded_by=actor)
    secret = Asset.objects.create(original_filename="secret.mp4", media_type="video", uploaded_by=actor, is_sensitive=True)
    values = deepcopy(DEFAULTS)
    values.update(entrance_mode="selected", entrance_assets=[secret.pk, image.pk])
    saved = api.put("/api/dashboard-layout/", {"expected_revision": 0, "settings": values}, format="json")
    assert saved.status_code == 200
    assert [item["id"] for item in saved.data["entrance_media"]] == [secret.pk, image.pk]
    viewer, _ = client("viewer")
    result = viewer.get("/api/dashboard-layout/").data
    assert result["settings"]["entrance_assets"] == [image.pk]
    assert "secret.mp4" not in str(result)
    values["entrance_assets"] = [image.pk, image.pk]
    assert api.put("/api/dashboard-layout/", {"expected_revision": 1, "settings": values}, format="json").status_code == 400


def test_old_layout_gets_entrance_defaults_without_migration():
    api, _ = client()
    legacy = deepcopy(DEFAULTS)
    legacy.pop("entrance_mode")
    legacy.pop("entrance_assets")
    DashboardLayout.objects.create(pk=1, settings=legacy)
    result = api.get("/api/dashboard-layout/").data
    assert result["settings"]["entrance_mode"] == "automatic"
    assert result["entrance_media"] == []
