import hashlib
import os
import shutil
from pathlib import Path, PurePosixPath
from uuid import uuid4

from django.conf import settings
from rest_framework.exceptions import APIException, ValidationError


class StorageUnavailable(APIException):
    status_code = 503
    default_detail = "Private media storage is unavailable. No existing file was replaced."
    default_code = "storage_unavailable"


class UploadLimitExceeded(APIException):
    status_code = 413
    default_detail = "Upload exceeds the configured size or batch limit."


class MediaStore:
    def __init__(self):
        try:
            self.root = Path(settings.MEDIA_ROOT).resolve()
            if settings.MEDIA_REQUIRE_EXISTING_ROOT and not self.root.is_dir():
                raise StorageUnavailable()
            if settings.MEDIA_STORAGE_SENTINEL:
                marker = (self.root / settings.MEDIA_STORAGE_SENTINEL).resolve()
                if not marker.is_relative_to(self.root) or not marker.is_file():
                    raise StorageUnavailable()
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise StorageUnavailable() from error

    def path(self, key):
        if not key or key.startswith(("/", "\\")) or "\\" in key or ":" in key or "\x00" in key:
            raise ValidationError("Invalid private storage reference.")
        if ".." in PurePosixPath(key).parts:
            raise ValidationError("Invalid private storage reference.")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValidationError("Invalid private storage reference.")
        return path

    def allocate(self, prefix, suffix):
        key = f"{prefix}/{uuid4().hex}{suffix}"
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb"):
            pass
        return key, path

    def remove_staging(self, key):
        if not key.startswith(".staging/"):
            raise ValidationError("Only temporary upload staging files may be removed.")
        self.path(key).unlink(missing_ok=True)

    def stage(self, stream, limit):
        key, path = self.allocate(".staging", ".part")
        size = 0
        try:
            with path.open("wb") as target:
                for chunk in iter(lambda: stream.read(64 * 1024), b""):
                    size += len(chunk)
                    if size > limit:
                        raise UploadLimitExceeded()
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            if not size:
                raise ValidationError({"file": "Empty files are not accepted."})
            return key, path, size
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def publish(self, source, suffix):
        key, target = self.allocate("originals", suffix)
        try:
            # Only the newly allocated UUID file is opened, never an existing original.
            with source.open("rb") as incoming, target.open("wb") as output:
                shutil.copyfileobj(incoming, output, 1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            return key
        except Exception:
            target.unlink(missing_ok=True)
            raise


def checksum(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size
