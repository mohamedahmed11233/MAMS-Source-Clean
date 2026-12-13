import logging
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.access import is_administrator, visible_classified
from apps.core.records import save_record
from apps.security.barrier import media_barrier

from .media import validate_media
from .models import Asset
from .storage import MediaStore, StorageUnavailable, UploadLimitExceeded, checksum

logger = logging.getLogger(__name__)


@media_barrier()
def ingest_path(*, path, filename, actor, options=None, provenance=None):
    options = dict(options or {})
    sensitive = options.get("is_sensitive", False)
    if sensitive and not is_administrator(actor):
        raise ValidationError("Only administrators may create restricted assets.")
    store = MediaStore()
    published = None
    try:
        if path.stat().st_size > settings.MEDIA_MAX_FILE_BYTES:
            raise UploadLimitExceeded()
        kind = validate_media(path, filename)
        digest, size = checksum(path)
        with transaction.atomic():
            lock = int.from_bytes(bytes.fromhex(digest)[:8], "big", signed=True) ^ int(sensitive)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock])
            candidates = (
                visible_classified(Asset.objects.all(), actor)
                .filter(checksum=digest, size_bytes=size, is_sensitive=sensitive)
                .exclude(storage_key="")
            )
            for candidate in candidates:
                try:
                    if checksum(store.path(candidate.storage_key)) == (digest, size):
                        return candidate, True
                except OSError:
                    continue
            published = store.publish(path, Path(filename).suffix.lower())
            if checksum(store.path(published)) != (digest, size):
                raise ValidationError(
                    {"file": "The source changed or storage verification failed. Retry the upload."}
                )
            asset = save_record(
                model=Asset,
                data={
                    **options,
                    "original_filename": filename,
                    "media_type": kind,
                    "storage_key": published,
                    "checksum": digest,
                    "size_bytes": size,
                    "uploaded_at": timezone.now(),
                    "processing_status": "pending",
                },
                actor=actor,
                defaults={"uploaded_by": provenance or actor},
            )
            from .tasks import dispatch_processing

            transaction.on_commit(lambda: dispatch_processing(asset.pk))
        asset.refresh_from_db()
        return asset, False
    except Exception as error:
        if published:
            try:
                committed = Asset.objects.filter(storage_key=published).exists()
            except Exception:
                committed = True  # Prefer an orphan to destroying committed data on DB outages.
            if not committed:
                store.path(published).unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise StorageUnavailable() from error
        raise


def ingest_stream(*, stream, filename, actor, options=None):
    store = MediaStore()
    staged = None
    try:
        staged, path, _ = store.stage(
            stream, min(settings.MEDIA_MAX_DIRECT_BYTES, settings.MEDIA_MAX_FILE_BYTES)
        )
        return ingest_path(path=path, filename=filename, actor=actor, options=options)
    except OSError as error:
        raise StorageUnavailable() from error
    finally:
        if staged:
            try:
                store.remove_staging(staged)
            except OSError:
                logger.warning("Temporary upload staging cleanup needs operator attention.")
