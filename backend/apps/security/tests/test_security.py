import hashlib
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError as ModelValidationError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assets.models import Asset, Tag
from apps.projects.models import Assignment, ProjectVersion
from apps.security.models import AccessPolicy, AuditEvent, ObjectGrant, RecycleEntry
from apps.security.recycle import purge_expired, restore, trash

pytestmark = pytest.mark.django_db


def restrict(target, user=None, **capabilities):
    policy, _ = AccessPolicy.objects.get_or_create(
        resource=target._meta.label_lower, object_id=target.pk
    )
    if user:
        ObjectGrant.objects.create(policy=policy, user=user, **capabilities)
    return policy


@pytest.fixture
def stored(settings, tmp_path, editor):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir()
    content = b"private original bytes"
    path = settings.MEDIA_ROOT / "owned.jpg"
    path.write_bytes(content)
    (settings.MEDIA_ROOT / "preview.jpg").write_bytes(b"derived preview")
    (settings.MEDIA_ROOT / "thumbnail.jpg").write_bytes(b"derived thumbnail")
    return Asset.objects.create(
        original_filename="owned.jpg",
        media_type="image",
        uploaded_by=editor,
        storage_key="owned.jpg",
        preview_key="preview.jpg",
        thumbnail_key="thumbnail.jpg",
        preview_mime="image/jpeg",
        processing_status="ready",
        checksum=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
    )


def test_restricted_public_asset_hidden_from_search_details_duplicate_scope(
    viewer_client, editor_client, asset
):
    restrict(asset)
    assert viewer_client.get("/api/assets/", {"q": asset.original_filename}).data["count"] == 0
    for action in ("", "download/", "preview/", "thumbnail/", "related/"):
        assert viewer_client.get(f"/api/assets/{asset.pk}/" + action).status_code == 404
    assert editor_client.patch(f"/api/assets/{asset.pk}/", {"notes": "denied"}).status_code == 404


def test_explicit_sensitive_grant_and_revocation_immediate(private_asset, viewer, viewer_client):
    policy = restrict(private_asset, viewer, can_view=True)
    assert viewer_client.get(f"/api/assets/{private_asset.pk}/").status_code == 200
    assert (
        viewer_client.get("/api/assets/", {"q": private_asset.original_filename}).data["count"] == 1
    )
    policy.grants.all().delete()
    assert viewer_client.get(f"/api/assets/{private_asset.pk}/").status_code == 404


def test_distinct_preview_download_and_edit_capabilities(stored, editor, editor_client):
    policy = restrict(
        stored, editor, can_view=True, can_preview=True, can_download=False, can_edit=False
    )
    data = editor_client.get(f"/api/assets/{stored.pk}/").data
    assert data["preview_url"] and data["download_url"] is None
    response = editor_client.get(f"/api/assets/{stored.pk}/preview/")
    assert response.status_code == 200
    b"".join(response.streaming_content)
    assert editor_client.get(f"/api/assets/{stored.pk}/download/").status_code == 404
    assert editor_client.patch(f"/api/assets/{stored.pk}/", {"notes": "denied"}).status_code == 404
    policy.grants.update(can_preview=False, can_download=True, can_edit=True)
    response = editor_client.get(f"/api/assets/{stored.pk}/download/")
    assert response.status_code == 200
    b"".join(response.streaming_content)
    assert editor_client.get(f"/api/assets/{stored.pk}/preview/").status_code == 404
    assert editor_client.patch(f"/api/assets/{stored.pk}/", {"notes": "allowed"}).status_code == 200


@pytest.mark.parametrize("media_type", ["image", "video"])
def test_preview_cannot_bypass_original_download_permission(
    stored, editor, editor_client, media_type
):
    restrict(stored, editor, can_view=True, can_preview=True, can_download=False)
    Asset.all_objects.filter(pk=stored.pk).update(
        media_type=media_type, preview_key=stored.storage_key
    )
    assert editor_client.get(f"/api/assets/{stored.pk}/").data["preview_url"] is None
    assert editor_client.get(f"/api/assets/{stored.pk}/preview/").status_code == 404


def test_viewer_grant_does_not_override_role_ceiling(viewer, viewer_client, asset):
    restrict(asset, viewer, can_view=True, can_edit=True)
    assert viewer_client.get(f"/api/assets/{asset.pk}/").status_code == 200
    assert viewer_client.patch(f"/api/assets/{asset.pk}/", {"notes": "denied"}).status_code == 403


def test_project_scope_applies_to_children_assignments_calendar_and_history(
    project, editor, viewer_client, editor_client
):
    version = ProjectVersion.objects.create(project=project, number=1, created_by=editor)
    Assignment.objects.create(user=editor, project=project, role="editor")
    restrict(project)
    assert viewer_client.get("/api/versions/", {"project": project.pk}).data["count"] == 0
    assert viewer_client.get("/api/assignments/").data["count"] == 0
    assert viewer_client.get(f"/api/versions/{version.pk}/").status_code == 404
    assert viewer_client.get(f"/api/projects/{project.pk}/workflow/").status_code == 404
    assert (
        editor_client.post("/api/versions/", {"project": project.pk}, format="json").status_code
        == 400
    )


def test_read_only_project_grant_cannot_change_child_or_workflow(project, editor, editor_client):
    restrict(project, editor, can_view=True)
    assert editor_client.get(f"/api/projects/{project.pk}/").status_code == 200
    assert (
        editor_client.post(
            f"/api/projects/{project.pk}/production/",
            {"status": "filmed", "expected_status": "planned"},
        ).status_code
        == 404
    )
    assert (
        editor_client.post("/api/versions/", {"project": project.pk}, format="json").status_code
        == 403
    )


def test_hidden_taxonomy_matches_options_and_serialization_are_scoped(asset, viewer_client):
    tag = Tag.objects.create(name="Invisible ACL label")
    asset.tags.add(tag)
    restrict(tag)
    assert viewer_client.get("/api/assets/", {"q": tag.name}).data["count"] == 0
    assert viewer_client.get("/api/library/options/", {"kind": "tag"}).data["count"] == 0
    assert viewer_client.get(f"/api/assets/{asset.pk}/").data["tag_labels"] == []


def test_editor_preserves_hidden_and_recycled_taxonomy_links(asset, editor_client, administrator):
    tag = Tag.objects.create(name="Restricted tag")
    asset.tags.add(tag)
    restrict(tag)
    assert (
        editor_client.patch(f"/api/assets/{asset.pk}/", {"tag_ids": []}, format="json").status_code
        == 200
    )
    assert asset.tags.through.objects.filter(asset_id=asset.pk, tag_id=tag.pk).exists()
    trash(tag, administrator)
    assert (
        editor_client.patch(f"/api/assets/{asset.pk}/", {"tag_ids": []}, format="json").status_code
        == 200
    )
    assert asset.tags.through.objects.filter(asset_id=asset.pk, tag_id=tag.pk).exists()


def test_permission_api_admin_only_strict_and_audited(admin_client, editor_client, asset, viewer):
    body = {
        "resource": "assets.asset",
        "object_id": asset.pk,
        "restricted": True,
        "grants": [{"user": viewer.pk, "can_view": True}],
    }
    assert editor_client.post("/api/security/permissions/", body, format="json").status_code == 403
    assert admin_client.post("/api/security/permissions/", body, format="json").status_code == 200
    assert AuditEvent.objects.filter(action="permissions_changed", object_id=asset.pk).exists()
    assert (
        admin_client.post(
            "/api/security/permissions/", {**body, "unexpected": "field"}, format="json"
        ).status_code
        == 400
    )
    assert (
        admin_client.post(
            "/api/security/permissions/",
            {**body, "grants": [{"user": viewer.pk, "can_view": False, "can_edit": True}]},
            format="json",
        ).status_code
        == 400
    )


def test_soft_delete_restores_same_asset_bytes_and_policy(
    stored, editor_client, admin_client, administrator, settings
):
    original = (settings.MEDIA_ROOT / stored.storage_key).read_bytes()
    assert editor_client.delete(f"/api/assets/{stored.pk}/").status_code == 204
    assert not Asset.objects.filter(pk=stored.pk).exists()
    assert Asset.all_objects.get(pk=stored.pk).deleted_at
    assert (settings.MEDIA_ROOT / stored.storage_key).read_bytes() == original
    assert admin_client.get(f"/api/assets/{stored.pk}/download/").status_code == 404
    entry = RecycleEntry.objects.get(resource="assets.asset", object_id=stored.pk)
    assert entry.expires_at - entry.deleted_at == timedelta(days=30)
    assert admin_client.post(f"/api/security/recycle/{entry.pk}/restore/", {}).status_code == 200
    assert Asset.objects.get(pk=stored.pk).checksum == stored.checksum
    assert (settings.MEDIA_ROOT / stored.storage_key).read_bytes() == original


def test_project_trash_hides_descendants_without_cascading_asset_data(
    project, asset, editor, editor_client, viewer_client, administrator
):
    project.assets.add(asset)
    version = ProjectVersion.objects.create(project=project, number=1, created_by=editor)
    trash(project, editor)
    assert viewer_client.get("/api/versions/").data["count"] == 0
    assert viewer_client.get(f"/api/versions/{version.pk}/").status_code == 404
    assert viewer_client.get(f"/api/assets/{asset.pk}/").data["projects"] == []
    assert Asset.objects.filter(pk=asset.pk).exists()
    restore(
        RecycleEntry.objects.get(object_id=project.pk, resource="projects.project").pk,
        administrator,
    )
    assert viewer_client.get(f"/api/versions/{version.pk}/").status_code == 200


def test_recycled_occurrence_no_longer_links_assets_into_project(
    occurrence, asset, editor, viewer_client
):
    occurrence.assets.add(asset)
    trash(occurrence, editor)
    assert viewer_client.get("/api/assets/", {"project": occurrence.project_id}).data["count"] == 0
    assert viewer_client.get(f"/api/assets/{asset.pk}/").data["projects"] == []


def test_unexpired_or_referenced_assets_never_purged(stored, project, administrator):
    project.assets.add(stored)
    trash(stored, administrator)
    assert purge_expired() == 0
    assert purge_expired(timezone.now() + timedelta(days=31)) == 0
    assert Asset.all_objects.filter(pk=stored.pk).exists()


def test_purge_expired_only_unreferenced_owned_files(
    stored, administrator, settings, django_capture_on_commit_callbacks
):
    other = settings.MEDIA_ROOT / "unrelated.jpg"
    other.write_bytes(b"retain")
    trash(stored, administrator)
    with django_capture_on_commit_callbacks(execute=True):
        assert purge_expired(timezone.now() + timedelta(days=31)) == 1
    assert not Asset.all_objects.filter(pk=stored.pk).exists()
    assert not (settings.MEDIA_ROOT / stored.storage_key).exists()
    assert other.read_bytes() == b"retain"


def test_audit_actor_reads_writes_redaction_and_immutability(
    editor_client, admin_client, asset, editor
):
    response = editor_client.patch(
        f"/api/assets/{asset.pk}/", {"notes": "private search text and password=secret"}
    )
    assert response.status_code == 200
    events = list(AuditEvent.objects.filter(actor=editor))
    assert events and any(row.action == "record_updated" for row in events)
    assert "private search text" not in str([row.details for row in events])
    assert "secret" not in str([row.details for row in events])
    assert (
        admin_client.get(
            "/api/security/audit/", {"resource": "assets.asset", "object_id": asset.pk}
        ).data["count"]
        >= 1
    )
    assert editor_client.get("/api/security/audit/").status_code == 403
    row = events[0]
    row.action = "forged"
    with pytest.raises(ModelValidationError):
        row.save()
    assert admin_client.delete(f"/api/security/audit/{row.pk}/").status_code == 405


@pytest.mark.parametrize("path", ["audit/", "recycle/", "backups/", "storage/", "permissions/"])
def test_security_endpoints_reject_viewers_anonymous(viewer_client, path):
    assert viewer_client.get("/api/security/" + path).status_code == 403
    assert APIClient().get("/api/security/" + path).status_code == 403


def test_storage_alert_threshold_and_no_raw_paths(admin_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.BACKUP_ROOT = ""
    settings.STORAGE_ALERT_PERCENT = 85
    with patch(
        "apps.security.operations.shutil.disk_usage",
        return_value=type("Usage", (), {"total": 1000, "used": 900, "free": 100})(),
    ):
        response = admin_client.get("/api/security/storage/")
    assert response.status_code == 200 and response.data["used_percent"] == 90
    assert {row["kind"] for row in response.data["alerts"]} == {"capacity", "backup_unconfigured"}
    assert str(tmp_path) not in str(response.data)


def test_security_mutations_require_csrf(administrator, asset):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(administrator)
    assert (
        client.post(
            "/api/security/permissions/",
            {"resource": "assets.asset", "object_id": asset.pk, "grants": []},
            format="json",
        ).status_code
        == 403
    )


def test_uuid_import_identity_audit_does_not_overflow(editor):
    from apps.assets.models import ImportJob

    asset = Asset.objects.create(
        original_filename="test.jpg", media_type="image", uploaded_by=editor
    )
    job = ImportJob.objects.create(owner=editor, root_alias="test", subdirectory="")
    job.assets.add(asset)
    assert AuditEvent.objects.filter(
        resource="assets.importjob", object_key=str(job.pk), action="relationships_add"
    ).exists()


def test_sensitive_editor_cannot_declassify_granted_asset(private_asset, editor, editor_client):
    restrict(private_asset, editor, can_view=True, can_edit=True)
    assert (
        editor_client.patch(
            f"/api/assets/{private_asset.pk}/", {"notes": "permitted edit"}
        ).status_code
        == 200
    )
    assert (
        editor_client.patch(f"/api/assets/{private_asset.pk}/", {"is_sensitive": False}).status_code
        == 400
    )
    private_asset.refresh_from_db()
    assert private_asset.is_sensitive is True


def test_recycled_versions_reserve_numbers_and_project_type(project, editor, editor_client):
    from apps.projects.services import create_version

    first = create_version(data={"project": project}, actor=editor)
    trash(first, editor)
    second = create_version(data={"project": project}, actor=editor)
    assert second.number == first.number + 1
    trash(second, editor)
    assert (
        editor_client.patch(
            f"/api/projects/{project.pk}/", {"project_type": "one_time"}
        ).status_code
        == 400
    )
    assert purge_expired(timezone.now() + timedelta(days=31)) == 0
