import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.assets.importing import create_import, run_import
from apps.assets.models import Asset, ImportJob

pytestmark = pytest.mark.django_db


def test_import_copies_without_changing_legacy_files(
    administrator, image_bytes, tmp_path, settings
):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "first.jpg").write_bytes(image_bytes)
    (legacy / "copy.jpg").write_bytes(image_bytes)
    (legacy / "notes.txt").write_text("preserve me")
    (legacy / "invalid.jpg").write_bytes(b"not valid")
    settings.MEDIA_IMPORT_ROOTS = {"legacy": str(legacy)}
    job = create_import(actor=administrator, data={"root_alias": "legacy"}, enqueue=False)
    assert run_import(job.pk) == "complete"
    job.refresh_from_db()
    assert (job.imported, job.duplicates, job.errors, job.skipped) == (1, 1, 1, 1)
    assert Asset.objects.count() == 1 and Asset.objects.get().is_sensitive
    assert (legacy / "first.jpg").read_bytes() == (legacy / "copy.jpg").read_bytes() == image_bytes
    assert (legacy / "notes.txt").read_text() == "preserve me"
    second = create_import(actor=administrator, data={"root_alias": "legacy"}, enqueue=False)
    run_import(second.pk)
    second.refresh_from_db()
    assert second.imported == 0 and second.duplicates == 2
    assert Asset.objects.count() == 1


def test_import_api_aliases_only_and_admin_permissions(
    admin_client, editor_client, tmp_path, settings
):
    settings.MEDIA_IMPORT_ROOTS = {"legacy": str(tmp_path)}
    response = admin_client.get("/api/imports/roots/")
    assert response.json() == {"roots": ["legacy"]}
    assert str(tmp_path) not in str(response.json())
    assert editor_client.get("/api/imports/").status_code == 403
    assert admin_client.post("/api/imports/", {"root_alias": "missing"}).status_code == 400
    assert (
        admin_client.post(
            "/api/imports/", {"root_alias": "legacy", "subdirectory": "../outside"}
        ).status_code
        == 400
    )
    result = admin_client.post("/api/imports/", {"root_alias": "legacy"})
    assert result.status_code == 202
    assert "owner" not in result.json()


def test_scan_command_and_role_revocation(administrator, editor, tmp_path, settings):
    settings.MEDIA_IMPORT_ROOTS = {"empty": str(tmp_path)}
    with pytest.raises(CommandError):
        call_command("scan_media", root="empty", actor=editor.username)
    call_command("scan_media", root="empty", actor=administrator.username)
    assert ImportJob.objects.get().state == "complete"
    job = create_import(actor=administrator, data={"root_alias": "empty"}, enqueue=False)
    administrator.is_active = False
    administrator.save()
    assert run_import(job.pk) == "failed"


def test_import_limit_does_not_silently_report_complete(
    administrator, image_bytes, tmp_path, settings
):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "first.jpg").write_bytes(image_bytes)
    (legacy / "second.jpg").write_bytes(image_bytes)
    settings.MEDIA_IMPORT_ROOTS = {"legacy": str(legacy)}
    settings.MEDIA_IMPORT_MAX_FILES = 1
    job = create_import(actor=administrator, data={"root_alias": "legacy"}, enqueue=False)
    assert run_import(job.pk) == "failed"
    assert (legacy / "second.jpg").exists()
