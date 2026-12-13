import os
from pathlib import Path, PurePosixPath

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .ingestion import ingest_path
from .media import file_kind
from .models import ImportJob
from .storage import MediaStore


def import_directory(alias, subdirectory=""):
    configured = settings.MEDIA_IMPORT_ROOTS.get(alias)
    if not configured:
        raise ValidationError({"root_alias": "Unknown import root alias."})
    if (
        subdirectory.startswith(("/", "\\"))
        or "\\" in subdirectory
        or ":" in subdirectory
        or ".." in PurePosixPath(subdirectory).parts
    ):
        raise ValidationError(
            {"subdirectory": "Use a relative directory inside the configured root."}
        )
    root = Path(configured).resolve()
    target = (root / subdirectory).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        raise ValidationError({"subdirectory": "Import directory is unavailable."})
    return root, target


def outside_import_tree(path, root, managed):
    return not (path.is_relative_to(root) or path.is_relative_to(managed))


def safe_source_path(root, relative, managed):
    """Validate each original path component before following it."""
    if relative in ("", "."):
        return root
    parts = relative.replace("\\", "/").split("/")
    if any(
        part in ("", ".", "..") or ":" in part or any(ord(character) < 32 for character in part)
        for part in parts
    ):
        raise ValidationError("Use a relative source path within the approved root.")
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValidationError("Source path contains a symlink or junction.")
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or resolved.is_relative_to(managed):
        raise ValidationError("Source path escapes the approved root or overlaps managed storage.")
    return path


def dispatch_import(job_id):
    try:
        scan_import.apply_async(args=[str(job_id)], retry=False)
    except Exception:
        ImportJob.objects.filter(pk=job_id, state="pending").update(
            state="queue_failed", error_code="queue_unavailable"
        )


@transaction.atomic
def create_import(*, actor, data, enqueue=True):
    import_directory(data["root_alias"], data.get("subdirectory", ""))
    job = ImportJob.objects.create(owner=actor, **data)
    if enqueue:
        transaction.on_commit(lambda: dispatch_import(job.pk))
    return job


def run_import(job_id):
    with transaction.atomic():
        job = ImportJob.objects.select_for_update().select_related("owner").get(pk=job_id)
        if job.state not in ("pending", "queue_failed"):
            return job.state
        if not job.owner.is_active or job.owner.effective_role != "administrator":
            job.state, job.error_code = "failed", "authorization_changed"
            job.save()
            return job.state
        job.state, job.error_code = "running", ""
        job.save()
    try:
        root, target = import_directory(job.root_alias, job.subdirectory)
        managed = MediaStore().root
        if target.is_relative_to(managed):
            raise ValidationError("Managed storage cannot be scanned as a legacy source.")
        allowed = {
            extension for extensions in settings.MEDIA_FORMATS.values() for extension in extensions
        }

        def walk_error(error):
            raise OSError("Import directory unavailable.")

        for folder, directories, filenames in os.walk(
            target, followlinks=False, onerror=walk_error
        ):
            directories[:] = sorted(
                name
                for name in directories
                if not (Path(folder) / name).is_symlink()
                and not (Path(folder) / name).is_junction()
                and (Path(folder) / name).resolve().is_relative_to(root)
                and not (Path(folder) / name).resolve().is_relative_to(managed)
            )
            for name in sorted(filenames):
                job.owner.refresh_from_db()
                if not job.owner.is_active or job.owner.effective_role != "administrator":
                    raise PermissionError("Import authorization changed.")
                path = Path(folder) / name
                job.scanned += 1
                if job.scanned > settings.MEDIA_IMPORT_MAX_FILES:
                    raise RuntimeError("import_limit_reached")
                if (
                    path.is_symlink()
                    or not path.resolve().is_relative_to(root)
                    or path.suffix.lower() not in allowed
                ):
                    job.skipped += 1
                    continue
                try:
                    file_kind(name)
                    asset, duplicate = ingest_path(
                        path=path,
                        filename=name,
                        actor=job.owner,
                        options={"is_sensitive": job.is_sensitive},
                    )
                    job.assets.add(asset)
                    if duplicate:
                        job.duplicates += 1
                    else:
                        job.imported += 1
                except Exception:
                    job.errors += 1
                job.save()
        job.state, job.completed_at = "complete", timezone.now()
        job.save()
    except Exception:
        job.state, job.error_code, job.completed_at = "failed", "import_failed", timezone.now()
        job.save()
    return job.state


@shared_task(soft_time_limit=3600, time_limit=3700)
def scan_import(job_id):
    return run_import(job_id)
