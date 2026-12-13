"""Verified private snapshots and non-overwriting restore into an isolated target."""

import json
import os
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.assets.storage import checksum

from .barrier import media_barrier
from .context import write_audit
from .models import BackupRun


def root():
    if not settings.BACKUP_ROOT:
        raise ValidationError("Configure a private backup destination first.")
    target = Path(settings.BACKUP_ROOT).resolve()
    media = Path(settings.MEDIA_ROOT).resolve()
    if target == media or target.is_relative_to(media) or media.is_relative_to(target):
        raise ValidationError("Backup destination and media storage must be separate trees.")
    if not target.is_dir():
        raise ValidationError("The configured backup destination must already exist.")
    if settings.BACKUP_STORAGE_SENTINEL:
        marker = target / settings.BACKUP_STORAGE_SENTINEL
        if (
            marker.is_symlink()
            or not marker.resolve().is_relative_to(target)
            or not marker.is_file()
        ):
            raise ValidationError("Backup destination marker is missing.")
    return target


def pg_command(binary, arguments, database=None):
    db = settings.DATABASES["default"]
    command = [
        str(binary),
        "--host",
        db["HOST"],
        "--port",
        str(db["PORT"]),
        "--username",
        db["USER"],
        "--no-password",
    ]
    if database:
        command += ["--dbname", database]
    env = {**os.environ, "PGPASSWORD": db["PASSWORD"]}
    subprocess.run(
        command + arguments,
        check=True,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=settings.BACKUP_COMMAND_TIMEOUT,
    )


def checked_path(directory, key):
    if (
        not isinstance(key, str)
        or not key
        or "\\" in key
        or ":" in key
        or ".." in Path(key).parts
        or Path(key).is_absolute()
    ):
        raise ValidationError("Invalid backup member.")
    path = directory / key
    if (
        path.is_symlink()
        or not path.resolve().is_relative_to(directory.resolve())
        or not path.is_file()
    ):
        raise ValidationError("Backup member is missing or outside its snapshot.")
    return path


def verify_snapshot(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("format") != "mams-backup-v1"
        or not isinstance(manifest.get("files"), dict)
        or "database.dump" not in manifest["files"]
    ):
        raise ValidationError("Unrecognized or incomplete backup.")
    for key, info in manifest["files"].items():
        if checksum(checked_path(directory, key)) != (info["sha256"], info["size"]):
            raise ValidationError("Backup integrity verification failed.")
    return manifest


def create_backup():
    destination = root()
    run = BackupRun.objects.create()
    key = "backup_" + run.id.hex
    directory = destination / key
    temporary = destination / (".partial_" + run.id.hex)
    temporary.mkdir(mode=0o700)
    try:
        with media_barrier(exclusive=True):
            pg_command(
                settings.PG_DUMP_BINARY,
                ["--format=custom", "--file", str(temporary / "database.dump")],
                settings.DATABASES["default"]["NAME"],
            )
            media = Path(settings.MEDIA_ROOT).resolve()
            if not media.is_dir():
                raise ValidationError("Private media storage must exist for backup.")
            for folder, directories, files in os.walk(media, followlinks=False):
                directories[:] = [name for name in directories if name != ".staging"]
                if any((Path(folder) / name).is_symlink() for name in directories + files):
                    raise ValidationError("Media symlinks are not accepted in a managed snapshot.")
                for filename in files:
                    source = Path(folder) / filename
                    target = temporary / "media" / source.relative_to(media)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
            files = {}
            for path in temporary.rglob("*"):
                if path.is_file():
                    digest, size = checksum(path)
                    files[path.relative_to(temporary).as_posix()] = {"sha256": digest, "size": size}
            from apps.assets.models import Asset

            for asset in Asset.all_objects.exclude(storage_key="").iterator():
                original = files.get("media/" + asset.storage_key)
                if original is None or (
                    asset.checksum
                    and (original["sha256"], original["size"]) != (asset.checksum, asset.size_bytes)
                ):
                    raise ValidationError("A referenced original is missing or changed.")
                if any(
                    key and "media/" + key not in files
                    for key in (asset.thumbnail_key, asset.preview_key)
                ):
                    raise ValidationError("A referenced derivative is missing.")
            manifest = {
                "format": "mams-backup-v1",
                "created_at": timezone.now().isoformat(),
                "files": files,
            }
            (temporary / "manifest.json").write_text(
                json.dumps(manifest, sort_keys=True), encoding="utf-8"
            )
            verify_snapshot(temporary)
            temporary.rename(directory)
        run.key = key
        run.state = "complete"
        run.completed_at = timezone.now()
        run.manifest = {
            "file_count": len(files),
            "total_bytes": sum(item["size"] for item in files.values()),
        }
        run.save()
        write_audit("backup_completed", "security.backuprun", details={"run": str(run.pk)})
        return run
    except Exception:
        run.state = "failed"
        run.error_code = "snapshot_failed"
        run.completed_at = timezone.now()
        run.save()
        # Partial snapshots remain visibly incomplete for operator diagnosis; never delete sources.
        raise ValidationError(
            "Backup failed; originals are preserved. Check destination and PostgreSQL tools."
        ) from None


def restore_backup(*, key, database, media_target):
    if not re.fullmatch(r"backup_[0-9a-f]{32}", key) or not re.fullmatch(
        r"mams_restore_[a-z0-9_]{1,40}", database
    ):
        raise ValidationError("Choose a managed backup and a new mams_restore_* database.")
    directory = root() / key
    if directory.is_symlink():
        raise ValidationError("Snapshot symlinks are not accepted.")
    manifest = verify_snapshot(directory)
    target = Path(media_target).resolve()
    live = Path(settings.MEDIA_ROOT).resolve()
    if (
        target == live
        or target.is_relative_to(live)
        or live.is_relative_to(target)
        or target.is_relative_to(root())
        or root().is_relative_to(target)
    ):
        raise ValidationError("Restore media must be isolated from live media and backups.")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValidationError("Restore media directory must be new or empty.")
    import psycopg
    from psycopg import sql

    config = settings.DATABASES["default"]
    with psycopg.connect(
        host=config["HOST"],
        port=config["PORT"],
        dbname=config["NAME"],
        user=config["USER"],
        password=config["PASSWORD"],
        autocommit=True,
    ) as admin:
        if admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,)).fetchone():
            raise ValidationError("Restore database already exists; no data was overwritten.")
        admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(database))
        )
    # Failure leaves an isolated target for inspection, preserving live databases.
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        pg_command(
            settings.PG_RESTORE_BINARY,
            ["--no-owner", "--no-privileges", "--exit-on-error", str(directory / "database.dump")],
            database,
        )
        for member in manifest["files"]:
            if member.startswith("media/"):
                relative = member[len("media/") :]
                output = target / relative
                if not output.resolve().is_relative_to(target):
                    raise ValidationError("Invalid restore path.")
                output.parent.mkdir(parents=True, exist_ok=True)
                with (
                    output.open("xb") as outgoing,
                    checked_path(directory, member).open("rb") as incoming,
                ):
                    shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
                info = manifest["files"][member]
                if checksum(output) != (info["sha256"], info["size"]):
                    raise ValidationError("Restored media verification failed.")
    except Exception:
        raise ValidationError(
            "Restore failed in its isolated target. Live data was not replaced."
        ) from None
    write_audit(
        "restore_verified", "security.backuprun", details={"backup": key, "database": database}
    )
    return {
        "database": database,
        "media_files": sum(key.startswith("media/") for key in manifest["files"]),
    }


def prune_backups(now=None):
    destination = root()
    now = now or timezone.now()
    keep = BackupRun.objects.filter(state="complete").order_by("-created_at").first()
    removed = 0
    for run in BackupRun.objects.filter(
        state="complete", created_at__lt=now - timedelta(days=settings.BACKUP_RETENTION_DAYS)
    ):
        if keep and keep.pk == run.pk:
            continue
        if not re.fullmatch(r"backup_[0-9a-f]{32}", run.key):
            continue
        directory = destination / run.key
        if directory.is_symlink() or not directory.resolve().is_relative_to(destination):
            continue
        if directory.is_dir() and not any(path.is_symlink() for path in directory.rglob("*")):
            verify_snapshot(directory)
            shutil.rmtree(directory)
            run.state = "expired"
            run.save()
            removed += 1
    return removed
