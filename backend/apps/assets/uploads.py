import logging
import shutil
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.core.access import is_administrator, visible_classified
from apps.users.models import User

from .ingestion import ingest_path
from .media import file_kind
from .models import Asset, UploadSession
from .storage import MediaStore, StorageUnavailable, UploadLimitExceeded

logger = logging.getLogger(__name__)


class UploadConflict(APIException):
    status_code = 409
    default_detail = "Upload state changed. Read the session offset before retrying."


def sessions_for(user):
    query = UploadSession.objects.select_related("asset", "owner")
    return (
        query
        if is_administrator(user)
        else query.filter(owner=user)
        .exclude(options__is_sensitive=True)
        .filter(Q(asset__isnull=True) | Q(asset__in=visible_classified(Asset.objects.all(), user)))
    )


def usable_session(session_id, actor):
    try:
        session = sessions_for(actor).select_for_update(of=("self",)).get(pk=session_id)
    except (UploadSession.DoesNotExist, ValueError) as error:
        raise NotFound() from error
    if session.state != "receiving" or session.expires_at <= timezone.now():
        raise UploadConflict()
    return session


@transaction.atomic
def create_session(*, actor, filename, size, options):
    file_kind(filename)
    if size <= 0 or size > settings.MEDIA_MAX_FILE_BYTES:
        raise UploadLimitExceeded()
    User.objects.select_for_update().get(pk=actor.pk)
    if (
        UploadSession.objects.filter(
            owner=actor, state="receiving", expires_at__gt=timezone.now()
        ).count()
        >= settings.MEDIA_MAX_OPEN_UPLOADS
    ):
        raise UploadLimitExceeded()
    store = MediaStore()
    key = None
    try:
        key, _ = store.allocate(".staging", ".part")
        return UploadSession.objects.create(
            owner=actor,
            filename=filename,
            expected_size=size,
            staging_key=key,
            options=options,
            expires_at=timezone.now() + timedelta(hours=settings.MEDIA_UPLOAD_TTL_HOURS),
        )
    except OSError as error:
        if key:
            store.path(key).unlink(missing_ok=True)
        raise StorageUnavailable() from error


def append_chunk(*, session_id, actor, stream, offset):
    store = MediaStore()
    chunk_key = None
    try:
        chunk_key, chunk, size = store.stage(stream, settings.MEDIA_CHUNK_BYTES)
        with transaction.atomic():
            session = usable_session(session_id, actor)
            if session.offset != offset:
                raise UploadConflict()
            if offset + size > session.expected_size:
                raise UploadLimitExceeded()
            with store.path(session.staging_key).open("r+b") as target, chunk.open("rb") as source:
                target.seek(0, 2)
                if target.tell() < offset:
                    raise UploadConflict()
                # Repair only this session's uncommitted tail after interrupted writes.
                target.truncate(offset)
                target.seek(offset)
                shutil.copyfileobj(source, target, 64 * 1024)
                target.flush()
                import os

                os.fsync(target.fileno())
            session.offset += size
            session.save(update_fields=["offset", "updated_at"])
            return session
    except OSError as error:
        raise StorageUnavailable() from error
    finally:
        if chunk_key:
            store.path(chunk_key).unlink(missing_ok=True)


def finish_session(*, session_id, actor, options):
    store = MediaStore()
    created_key = None
    try:
        with transaction.atomic():
            existing = (
                sessions_for(actor).select_for_update(of=("self",)).filter(pk=session_id).first()
            )
            if existing and existing.state == "complete":
                return existing
            session = usable_session(session_id, actor)
            if session.offset != session.expected_size:
                raise ValidationError("Upload is incomplete.")
            if store.path(session.staging_key).stat().st_size != session.expected_size:
                raise UploadConflict("The staged file size does not match the upload session.")
            asset, duplicate = ingest_path(
                path=store.path(session.staging_key),
                filename=session.filename,
                actor=actor,
                provenance=session.owner,
                options=options,
            )
            if not duplicate:
                created_key = asset.storage_key
            session.state, session.asset, session.duplicate = "complete", asset, duplicate
            session.save(update_fields=["state", "asset", "duplicate", "updated_at"])
        try:
            store.remove_staging(session.staging_key)
        except OSError:
            logger.warning("Completed upload staging cleanup needs operator attention.")
        session.asset.refresh_from_db()
        return session
    except Exception as error:
        if created_key:
            # Only a file created in this transaction may be removed after rollback.
            from .models import Asset

            if not Asset.objects.filter(storage_key=created_key).exists():
                store.path(created_key).unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise StorageUnavailable() from error
        raise


def cancel_session(*, session_id, actor):
    with transaction.atomic():
        session = sessions_for(actor).select_for_update(of=("self",)).filter(pk=session_id).first()
        if session is None:
            raise NotFound()
        if session.state == "complete":
            raise UploadConflict("A completed upload cannot be cancelled or deleted here.")
        session.state = "cancelled"
        session.save(update_fields=["state", "updated_at"])
    try:
        MediaStore().remove_staging(session.staging_key)
    except OSError as error:
        raise StorageUnavailable() from error
    return session
