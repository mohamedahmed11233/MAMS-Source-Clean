import io
import subprocess

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.assets.models import Asset
from apps.core.models import LoginMedia

pytestmark = pytest.mark.django_db


def test_browser_video_upload_and_public_range(admin_client, settings, tmp_path):
    video = tmp_path / "clip.mp4"
    subprocess.run(
        [
            settings.FFMPEG_BINARY,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=navy:s=64x64:d=0.2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        check=True,
        timeout=20,
    )
    response = admin_client.post(
        "/api/admin/login-media/",
        {"file": SimpleUploadedFile("clip.mp4", video.read_bytes(), content_type="video/mp4")},
        format="multipart",
    )
    assert response.status_code == 201
    item = response.data["items"][0]
    assert item["media_type"] == "video"
    response = APIClient().get(item["src"], HTTP_RANGE="bytes=0-15")
    assert response.status_code == 206
    assert len(b"".join(response.streaming_content)) == 16


@pytest.fixture(autouse=True)
def storage(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.MEDIA_REQUIRE_EXISTING_ROOT = False
    settings.MEDIA_STORAGE_SENTINEL = ""


def picture():
    stream = io.BytesIO()
    Image.new("RGB", (8, 8)).save(stream, format="PNG")
    return SimpleUploadedFile("art.png", stream.getvalue(), content_type="image/png")


def test_dedicated_upload_public_delivery_and_revocation(admin_client):
    public = APIClient()
    assert public.get("/api/login-media/").data == {"items": []}
    response = admin_client.post("/api/admin/login-media/", {"file": picture()}, format="multipart")
    assert response.status_code == 201
    assert Asset.objects.count() == 0
    item = public.get("/api/login-media/").data["items"][0]
    assert set(item) == {"id", "src", "media_type"}
    result = public.get(item["src"], HTTP_RANGE="bytes=0-7")
    assert result.status_code == 206
    assert b"".join(result.streaming_content) == b"\x89PNG\r\n\x1a\n"
    assert "no-store" in result["Cache-Control"]
    assert admin_client.delete(f"/api/admin/login-media/{item['id']}/").status_code == 204
    assert public.get(item["src"]).status_code == 404
    assert public.get("/api/login-media/").data["items"] == []
    assert LoginMedia.objects.count() == 1  # Removing publication retains the file.


def test_only_admin_can_manage(editor_client, viewer_client):
    for client in [APIClient(), editor_client, viewer_client]:
        assert client.get("/api/admin/login-media/").status_code in (401, 403)
        assert client.post(
            "/api/admin/login-media/", {"file": picture()}, format="multipart"
        ).status_code in (401, 403)
        assert client.put("/api/admin/login-media/", {"ids": []}, format="json").status_code in (
            401,
            403,
        )


def test_validation_and_order(admin_client, settings):
    assert (
        admin_client.post(
            "/api/admin/login-media/",
            {"file": SimpleUploadedFile("bad.png", b"invalid")},
            format="multipart",
        ).status_code
        == 400
    )
    assert (
        admin_client.post(
            "/api/admin/login-media/",
            {"file": SimpleUploadedFile("bad.svg", b"<svg/>")},
            format="multipart",
        ).status_code
        == 400
    )
    ids = []
    for _ in range(2):
        result = admin_client.post(
            "/api/admin/login-media/", {"file": picture()}, format="multipart"
        )
        assert result.status_code == 201
        ids = [x["id"] for x in result.data["items"]]
    assert (
        admin_client.put(
            "/api/admin/login-media/", {"ids": [ids[0], ids[0]]}, format="json"
        ).status_code
        == 400
    )
    result = admin_client.put("/api/admin/login-media/", {"ids": ids[::-1]}, format="json")
    assert result.status_code == 200
    assert [x["id"] for x in APIClient().get("/api/login-media/").data["items"]] == ids[::-1]
    settings.MEDIA_MAX_DIRECT_BYTES = 8
    assert admin_client.post(
        "/api/admin/login-media/", {"file": picture()}, format="multipart"
    ).status_code in (400, 413)
