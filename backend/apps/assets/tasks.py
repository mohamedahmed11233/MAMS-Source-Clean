import subprocess
import uuid
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.security.barrier import media_barrier

from .folder_import import run_folder_import
from .importing import scan_import
from .media import make_jpeg, metadata
from .models import Asset
from .storage import MediaStore, checksum

__all__ = ["process_asset", "run_folder_import", "scan_import"]


def dispatch_processing(asset_id):
    try:
        process_asset.apply_async(args=[asset_id], retry=False)
    except Exception:
        try:
            Asset.objects.filter(pk=asset_id, processing_status="pending").update(
                processing_status="queue_failed", processing_error="queue_unavailable"
            )
        except Exception:
            # The committed original is retained; a pending record can be retried after recovery.
            pass


@media_barrier()
def process_once(asset_id):
    token = uuid.uuid4()
    with transaction.atomic():
        asset = Asset.objects.select_for_update().get(pk=asset_id)
        if asset.processing_status == "ready":
            return "ready"
        if (
            asset.processing_status == "processing"
            and asset.processing_started_at
            and asset.processing_started_at
            > timezone.now() - timedelta(seconds=settings.MEDIA_TASK_TIME_LIMIT + 60)
        ):
            return "processing"
        if not asset.storage_key:
            return "no_file"
        asset.processing_status = "processing"
        asset.processing_token = token
        asset.processing_started_at = timezone.now()
        asset.processing_error = ""
        asset.save()
    keys = []
    try:
        store = MediaStore()
        original = store.path(asset.storage_key)
        if checksum(original) != (asset.checksum, asset.size_bytes):
            Asset.objects.filter(pk=asset_id, processing_token=token).update(
                integrity_status="invalid", integrity_checked_at=timezone.now()
            )
            raise ValueError("integrity_mismatch")
        values = metadata(original, asset.media_type)
        if asset.media_type in ("image", "video"):
            key, target = store.allocate("thumbnails", ".jpg")
            keys.append(key)
            make_jpeg(original, target, 480)
            values["thumbnail_key"] = key
        if asset.media_type == "image":
            key, target = store.allocate("previews", ".jpg")
            keys.append(key)
            make_jpeg(original, target, 1600)
            values["preview_key"] = key
        with transaction.atomic():
            current = Asset.objects.select_for_update().get(pk=asset_id)
            if current.processing_token != token:
                for key in keys:
                    store.path(key).unlink(missing_ok=True)
                return "superseded"
            for name, value in values.items():
                if name != "capture_date" or current.capture_date is None:
                    setattr(current, name, value)
            current.processing_status = "ready"
            current.processed_at = timezone.now()
            current.processing_error = ""
            current.integrity_status = "valid"
            current.integrity_checked_at = timezone.now()
            current.save()
        return "ready"
    except Exception:
        for key in keys:
            try:
                store.path(key).unlink(missing_ok=True)
            except OSError:
                pass
        Asset.objects.filter(pk=asset_id, processing_token=token).update(
            processing_status="failed", processing_error="processing_failed"
        )
        raise


@shared_task(
    bind=True,
    max_retries=3,
    soft_time_limit=settings.MEDIA_TASK_SOFT_TIMEOUT,
    time_limit=settings.MEDIA_TASK_TIME_LIMIT,
)
def process_asset(self, asset_id):
    try:
        return process_once(asset_id)
    except (OSError, TimeoutError, subprocess.TimeoutExpired) as error:
        raise self.retry(
            exc=RuntimeError("Media processing temporarily unavailable."), countdown=30
        ) from error
