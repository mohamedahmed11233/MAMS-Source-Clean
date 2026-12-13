from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import OperationalError
from django.utils import timezone
from rest_framework.exceptions import ValidationError as APIValidationError
from rest_framework.test import APIClient

from apps.assets.models import Asset, UploadSession
from apps.assets.storage import MediaStore, StorageUnavailable, checksum
from apps.assets.tasks import process_once

pytestmark = pytest.mark.django_db


def upload(client, data, name="photo.jpg", **options):
    return client.post(
        "/api/assets/upload/",
        {"file": SimpleUploadedFile(name, data, content_type="image/jpeg"), **options},
        format="multipart",
    )


def body(response):
    return b"".join(response.streaming_content)


def test_upload_stream_hash_storage_and_private_response(editor_client, image_bytes):
    result = upload(editor_client, image_bytes)
    assert result.status_code == 201, result.data
    data = result.json()
    asset = Asset.objects.get(pk=data["asset"]["id"])
    assert not data["duplicate"]
    assert checksum(MediaStore().path(asset.storage_key)) == (asset.checksum, len(image_bytes))
    assert asset.uploaded_at and asset.size_bytes == len(image_bytes)
    assert asset.processing_status == "pending"
    assert "storage_key" not in data["asset"] and "checksum" not in data["asset"]


def test_duplicates_preserve_original_and_do_not_create_extra_rows(editor_client, image_bytes):
    first = upload(editor_client, image_bytes)
    original = Asset.objects.get(pk=first.json()["asset"]["id"])
    second = upload(editor_client, image_bytes, name="copy.jpg")
    assert second.status_code == 200 and second.json()["duplicate"]
    assert second.json()["asset"]["id"] == original.pk
    assert Asset.objects.count() == 1
    assert MediaStore().path(original.storage_key).read_bytes() == image_bytes


def test_inaccessible_duplicate_not_disclosed(admin_client, editor_client, image_bytes):
    private = upload(admin_client, image_bytes, is_sensitive=True)
    public = upload(editor_client, image_bytes)
    assert private.status_code == public.status_code == 201
    assert not public.json()["duplicate"]
    assert private.json()["asset"]["id"] != public.json()["asset"]["id"]
    assert Asset.objects.count() == 2


def test_bad_existing_copy_never_discards_good_incoming(editor_client, image_bytes):
    original = upload(editor_client, image_bytes).json()["asset"]["id"]
    old = Asset.objects.get(pk=original)
    MediaStore().path(old.storage_key).write_bytes(b"damaged old file")
    second = upload(editor_client, image_bytes)
    assert second.status_code == 201 and not second.json()["duplicate"]
    assert MediaStore().path(old.storage_key).read_bytes() == b"damaged old file"
    assert Asset.objects.count() == 2


@pytest.mark.parametrize(
    "name,data",
    [
        ("empty.jpg", b""),
        ("bad.jpg", b"not an image"),
        ("unsafe.svg", b"<svg/>"),
        ("bad.mp4", b"#EXTM3U\nhttps://example.test/movie"),
        ("bad.psd", b"arbitrary bytes"),
    ],
)
def test_reject_invalid_or_disabled_content(editor_client, name, data):
    assert upload(editor_client, data, name=name).status_code == 400
    assert not Asset.objects.exists()


def test_extension_content_mismatch_rejected(editor_client, image_bytes):
    assert upload(editor_client, image_bytes, name="renamed.png").status_code == 400


def test_limits_applied_during_multipart_parsing(editor_client, image_bytes, settings):
    settings.MEDIA_MAX_DIRECT_BYTES = 10
    assert upload(editor_client, image_bytes).status_code == 413
    assert not Asset.objects.exists()


def test_bulk_upload_handles_duplicates_and_individual_failures(editor_client, image_bytes):
    response = editor_client.post(
        "/api/assets/bulk-upload/",
        {
            "files": [
                SimpleUploadedFile("first.jpg", image_bytes),
                SimpleUploadedFile("second.jpg", image_bytes),
                SimpleUploadedFile("bad.jpg", b"not an image"),
            ]
        },
        format="multipart",
    )
    assert response.status_code == 207, response.data
    assert [item["status"] for item in response.json()["results"]] == [201, 200, 400]
    assert Asset.objects.count() == 1


def test_actual_ffmpeg_metadata_thumbnail_and_image_preview(
    editor_client, viewer_client, image_bytes
):
    asset_id = upload(editor_client, image_bytes).json()["asset"]["id"]
    assert process_once(asset_id) == "ready"
    asset = Asset.objects.get(pk=asset_id)
    assert (asset.width, asset.height) == (64, 32)
    assert asset.capture_date and asset.capture_date.date().isoformat() == "2026-11-25"
    assert asset.thumbnail_key and asset.preview_key and asset.integrity_status == "valid"
    thumb = viewer_client.get(f"/api/assets/{asset_id}/thumbnail/")
    assert thumb.status_code == 200 and thumb["Content-Type"] == "image/jpeg"
    assert body(thumb).startswith(b"\xff\xd8")
    preview = viewer_client.get(f"/api/assets/{asset_id}/preview/")
    assert preview.status_code == 200 and body(preview).startswith(b"\xff\xd8")
    assert process_once(asset_id) == "ready"


def test_download_ranges_and_nosniff(editor_client, viewer_client, image_bytes):
    asset_id = upload(editor_client, image_bytes).json()["asset"]["id"]
    response = viewer_client.get(f"/api/assets/{asset_id}/download/", HTTP_RANGE="bytes=2-8")
    assert response.status_code == 206 and body(response) == image_bytes[2:9]
    assert response["Content-Range"] == f"bytes 2-8/{len(image_bytes)}"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "attachment" in response["Content-Disposition"]
    response = viewer_client.get(f"/api/assets/{asset_id}/download/", HTTP_RANGE="bytes=-5")
    assert body(response) == image_bytes[-5:]
    assert (
        viewer_client.get(
            f"/api/assets/{asset_id}/download/", HTTP_RANGE="bytes=999999-"
        ).status_code
        == 416
    )


def test_preview_download_permissions_and_immutable_file_fields(
    admin_client, editor_client, viewer_client, image_bytes
):
    asset_id = upload(admin_client, image_bytes, is_sensitive=True).json()["asset"]["id"]
    for route in ["download", "preview", "thumbnail", "verify"]:
        client_call = viewer_client.post if route == "verify" else viewer_client.get
        # Viewer cannot invoke verify; other reads must be scoped before touching storage.
        assert client_call(f"/api/assets/{asset_id}/{route}/").status_code in (403, 404)
    assert editor_client.get(f"/api/assets/{asset_id}/download/").status_code == 404
    assert APIClient().get(f"/api/assets/{asset_id}/download/").status_code == 403
    result = admin_client.patch(f"/api/assets/{asset_id}/", {"media_type": "video"})
    assert result.status_code == 400


def test_integrity_detection_preserves_file(editor_client, image_bytes):
    asset_id = upload(editor_client, image_bytes).json()["asset"]["id"]
    assert process_once(asset_id) == "ready"
    assert editor_client.post(f"/api/assets/{asset_id}/verify/").json()["matches"]
    asset = Asset.objects.get(pk=asset_id)
    MediaStore().path(asset.storage_key).write_bytes(b"changed")
    assert not editor_client.post(f"/api/assets/{asset_id}/verify/").json()["matches"]
    assert MediaStore().path(asset.storage_key).read_bytes() == b"changed"
    assert editor_client.get(f"/api/assets/{asset_id}/preview/").status_code == 409
    assert editor_client.get(f"/api/assets/{asset_id}/thumbnail/").status_code == 409
    assert editor_client.get(f"/api/assets/{asset_id}/").json()["preview_url"] is None


def test_queue_failure_recorded_and_retry_endpoint(
    editor_client, image_bytes, django_capture_on_commit_callbacks
):
    with patch(
        "apps.assets.tasks.process_asset.apply_async",
        side_effect=ConnectionError("private broker address"),
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = upload(editor_client, image_bytes)
    asset = Asset.objects.get(pk=response.json()["asset"]["id"])
    assert asset.processing_status == "queue_failed"
    assert asset.processing_error == "queue_unavailable"
    assert editor_client.post(f"/api/assets/{asset.pk}/process/").status_code == 202


def test_processing_failure_never_removes_original(editor_client, image_bytes):
    asset_id = upload(editor_client, image_bytes).json()["asset"]["id"]
    asset = Asset.objects.get(pk=asset_id)
    with patch("apps.assets.tasks.make_jpeg", side_effect=OSError("private NAS path")):
        with pytest.raises(OSError):
            process_once(asset_id)
    asset.refresh_from_db()
    assert asset.processing_status == "failed" and asset.processing_error == "processing_failed"
    assert MediaStore().path(asset.storage_key).read_bytes() == image_bytes


def test_storage_failure_sanitized_and_no_partial_asset(editor_client, image_bytes):
    with patch(
        "apps.assets.storage.MediaStore.publish", side_effect=OSError("private NAS credentials")
    ):
        response = upload(editor_client, image_bytes)
    assert response.status_code == 503
    assert "credentials" not in str(response.data)
    assert not Asset.objects.exists()


def test_storage_traversal_and_missing_required_mount(settings, tmp_path):
    store = MediaStore()
    for key in ["../outside", "/absolute", "C:\\secret", "x\\y"]:
        with pytest.raises(APIValidationError):
            store.path(key)
    original_key, original = store.allocate("originals", ".bin")
    original.write_bytes(b"must remain")
    with pytest.raises(APIValidationError):
        store.remove_staging(original_key)
    assert original.read_bytes() == b"must remain"
    settings.MEDIA_REQUIRE_EXISTING_ROOT = True
    settings.MEDIA_STORAGE_SENTINEL = ".mams-storage"
    with pytest.raises(StorageUnavailable):
        MediaStore()
    (settings.MEDIA_ROOT / ".mams-storage").write_text("fixture marker")
    assert MediaStore().root == store.root
    settings.MEDIA_ROOT = tmp_path / "missing-mount"
    settings.MEDIA_REQUIRE_EXISTING_ROOT = True
    with pytest.raises(StorageUnavailable):
        MediaStore()


def test_database_failure_is_sanitized_without_partial_asset(editor_client, image_bytes):
    with patch(
        "apps.assets.ingestion.connection.cursor",
        side_effect=OperationalError("private database password"),
    ):
        result = upload(editor_client, image_bytes)
    assert result.status_code == 503
    assert "password" not in str(result.json())
    assert not Asset.objects.exists()


def test_viewer_cannot_upload(viewer_client, image_bytes):
    assert upload(viewer_client, image_bytes).status_code == 403
    assert viewer_client.get("/api/upload-limits/").status_code == 403


def test_chunk_upload_offset_resume_complete_and_idempotency(editor_client, image_bytes):
    session = editor_client.post(
        "/api/uploads/", {"filename": "large.jpg", "size": len(image_bytes)}, format="json"
    )
    assert session.status_code == 201, session.data
    url = f"/api/uploads/{session.json()['id']}/"
    half = len(image_bytes) // 2
    response = editor_client.patch(
        url, image_bytes[:half], content_type="application/octet-stream", HTTP_UPLOAD_OFFSET="0"
    )
    assert response.status_code == 200 and response.json()["offset"] == half
    assert (
        editor_client.patch(
            url, image_bytes[:half], content_type="application/octet-stream", HTTP_UPLOAD_OFFSET="0"
        ).status_code
        == 409
    )
    assert editor_client.get(url).json()["offset"] == half
    assert editor_client.post(url + "complete/").status_code == 400
    assert (
        editor_client.patch(
            url,
            image_bytes[half:],
            content_type="application/octet-stream",
            HTTP_UPLOAD_OFFSET=str(half),
        ).status_code
        == 200
    )
    first = editor_client.post(url + "complete/")
    assert first.status_code == 200, first.data
    assert first.json()["state"] == "complete" and first.json()["asset"]["size_bytes"] == len(
        image_bytes
    )
    assert (
        editor_client.post(url + "complete/").json()["asset"]["id"] == first.json()["asset"]["id"]
    )
    assert Asset.objects.count() == 1


def test_chunk_owner_limits_cancel_and_expiry(
    editor_client, admin_client, editor, image_bytes, settings
):
    session = editor_client.post(
        "/api/uploads/", {"filename": "large.jpg", "size": len(image_bytes)}, format="json"
    ).json()
    url = f"/api/uploads/{session['id']}/"
    outsider = type(editor).objects.create_user("other-editor", role="editor")
    client = APIClient()
    client.force_authenticate(outsider)
    assert client.get(url).status_code == 404
    settings.MEDIA_CHUNK_BYTES = 2
    assert (
        editor_client.patch(
            url, b"123", content_type="application/octet-stream", HTTP_UPLOAD_OFFSET="0"
        ).status_code
        == 413
    )
    assert editor_client.post(url + "cancel/").json()["state"] == "cancelled"
    assert not MediaStore().path(UploadSession.objects.get(pk=session["id"]).staging_key).exists()
    expired = editor_client.post(
        "/api/uploads/", {"filename": "old.jpg", "size": 10}, format="json"
    ).json()
    UploadSession.objects.filter(pk=expired["id"]).update(
        expires_at=timezone.now() - timedelta(hours=1)
    )
    assert editor_client.post(f"/api/uploads/{expired['id']}/complete/").status_code == 409
    call_command("cleanup_uploads")
    assert UploadSession.objects.get(pk=expired["id"]).state == "cancelled"
    assert editor_client.post(f"/api/uploads/{expired['id']}/cancel/").status_code == 200


def test_completed_session_cannot_expose_reclassified_asset(editor_client, image_bytes):
    session = editor_client.post(
        "/api/uploads/", {"filename": "x.jpg", "size": len(image_bytes)}, format="json"
    ).json()
    url = f"/api/uploads/{session['id']}/"
    editor_client.patch(
        url, image_bytes, content_type="application/octet-stream", HTTP_UPLOAD_OFFSET="0"
    )
    response = editor_client.post(url + "complete/").json()
    Asset.objects.filter(pk=response["asset"]["id"]).update(is_sensitive=True)
    assert editor_client.get(url).status_code == 404
    assert editor_client.post(url + "complete/").status_code == 404
