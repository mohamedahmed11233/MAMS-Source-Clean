import io
import subprocess
import time
import wave
from unittest.mock import patch

import pytest
from celery.contrib.testing.worker import start_worker
from django.conf import settings
from PIL import Image

from apps.assets.ingestion import ingest_stream
from apps.assets.storage import MediaStore
from apps.assets.tasks import process_asset, process_once
from config.celery import app

pytestmark = pytest.mark.django_db


def test_real_video_processing_and_browser_preview(editor, editor_client, tmp_path):
    path = tmp_path / "clip.mp4"
    subprocess.run(
        [
            settings.FFMPEG_BINARY,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=64x48:d=0.4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    with path.open("rb") as source:
        asset, duplicate = ingest_stream(stream=source, filename="clip.mp4", actor=editor)
    assert not duplicate and process_once(asset.pk) == "ready"
    asset.refresh_from_db()
    assert (asset.width, asset.height) == (64, 48) and asset.duration_seconds > 0
    assert asset.preview_mime == "video/mp4"
    response = editor_client.get(f"/api/assets/{asset.pk}/preview/", HTTP_RANGE="bytes=0-15")
    assert response.status_code == 206 and response["Content-Type"] == "video/mp4"
    assert b"ftyp" in b"".join(response.streaming_content)


def test_real_audio_and_project_indexing(editor):
    audio = io.BytesIO()
    with wave.open(audio, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(8000)
        sound.writeframes(b"\x00\x00" * 800)
    audio.seek(0)
    asset, _ = ingest_stream(stream=audio, filename="audio.wav", actor=editor)
    assert process_once(asset.pk) == "ready"
    asset.refresh_from_db()
    assert asset.media_type == "audio" and asset.duration_seconds > 0
    assert not asset.preview_mime
    header = b"8BPS\x00\x01" + b"\x00" * 40
    project, _ = ingest_stream(stream=io.BytesIO(header), filename="edit.psd", actor=editor)
    assert project.media_type == "project_file" and process_once(project.pk) == "ready"
    assert MediaStore().path(project.storage_key).read_bytes() == header


def test_large_file_uses_multiple_chunks_without_full_file_reads(editor_client):
    stream = io.BytesIO()
    Image.new("RGB", (2048, 2048), "blue").save(stream, format="BMP")
    payload = stream.getvalue()
    assert len(payload) > settings.MEDIA_CHUNK_BYTES
    session = editor_client.post(
        "/api/uploads/", {"filename": "large.bmp", "size": len(payload)}, format="json"
    ).json()
    url = f"/api/uploads/{session['id']}/"
    for offset in range(0, len(payload), settings.MEDIA_CHUNK_BYTES):
        result = editor_client.patch(
            url,
            payload[offset : offset + settings.MEDIA_CHUNK_BYTES],
            content_type="application/octet-stream",
            HTTP_UPLOAD_OFFSET=str(offset),
        )
        assert result.status_code == 200, result.data
    result = editor_client.post(url + "complete/")
    assert result.status_code == 200 and result.json()["asset"]["size_bytes"] == len(payload)


@pytest.mark.django_db(transaction=True)
@pytest.mark.memory_worker
def test_actual_celery_worker_executes_media_task(editor, image_bytes):
    with patch("apps.assets.tasks.dispatch_processing"):
        asset, _ = ingest_stream(
            stream=io.BytesIO(image_bytes), filename="worker.jpg", actor=editor
        )
    # Memory transport is test-only; the application's configured broker remains Redis.
    with (
        patch.dict(app.conf.changes, {"broker_url": "memory://"}),
        patch.object(app, "_pool", None),
        patch.object(app.amqp, "_producer_pool", None),
        patch.object(process_asset, "ignore_result", True),
        patch.object(process_asset, "track_started", False),
    ):
        with start_worker(app, pool="solo", perform_ping_check=False, shutdown_timeout=10):
            process_asset.apply_async(args=[asset.pk], ignore_result=True)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                asset.refresh_from_db()
                if asset.processing_status in ("ready", "failed"):
                    break
                time.sleep(0.1)
            assert asset.processing_status == "ready", asset.processing_error
