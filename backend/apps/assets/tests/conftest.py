import io
from unittest.mock import patch

import pytest
from PIL import Image


@pytest.fixture(autouse=True)
def media_environment(settings, tmp_path, request):
    settings.MEDIA_ROOT = tmp_path / "private"
    settings.MEDIA_IMPORT_ROOTS = {}
    if request.node.get_closest_marker("memory_worker"):
        yield
    else:
        with patch("apps.assets.tasks.process_asset.apply_async"):
            yield


@pytest.fixture
def image_bytes():
    stream = io.BytesIO()
    image = Image.new("RGB", (64, 32), (120, 45, 200))
    exif = Image.Exif()
    exif[306] = "2026:11:25 10:15:00"
    image.save(stream, format="JPEG", exif=exif)
    return stream.getvalue()
