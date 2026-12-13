import hashlib
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
import pytest
from django.utils import timezone
from psycopg import sql
from rest_framework.exceptions import ValidationError

from apps.assets.models import Asset
from apps.security.backup import create_backup, prune_backups, restore_backup, root, verify_snapshot
from apps.security.models import BackupRun


@pytest.fixture
def backup_environment(settings, tmp_path):
    settings.BACKUP_ROOT = str(tmp_path / "backups")
    Path(settings.BACKUP_ROOT).mkdir()
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir()
    settings.BACKUP_RETENTION_DAYS = 30
    return tmp_path


@pytest.mark.django_db(transaction=True)
def test_real_postgresql_dump_media_restore_and_integrity(backup_environment, settings, editor):
    content = b"verified original restore fixture"
    (settings.MEDIA_ROOT / "restore.jpg").write_bytes(content)
    asset = Asset.objects.create(
        original_filename="restore.jpg",
        media_type="image",
        uploaded_by=editor,
        storage_key="restore.jpg",
        checksum=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
    )
    staging = settings.MEDIA_ROOT / ".staging"
    staging.mkdir()
    (staging / "partial").write_bytes(b"unfinished")
    run = create_backup()
    directory = Path(settings.BACKUP_ROOT) / run.key
    manifest = verify_snapshot(directory)
    assert "database.dump" in manifest["files"] and "media/restore.jpg" in manifest["files"]
    assert not any(".staging" in key for key in manifest["files"])
    target_database = "mams_restore_pytest_" + uuid4().hex[:20]
    target_media = backup_environment / "restored-media"
    result = restore_backup(key=run.key, database=target_database, media_target=target_media)
    assert result["media_files"] == 1 and (target_media / "restore.jpg").read_bytes() == content
    db = settings.DATABASES["default"]
    try:
        with psycopg.connect(
            host=db["HOST"],
            port=db["PORT"],
            dbname=target_database,
            user=db["USER"],
            password=db["PASSWORD"],
        ) as restored:
            row = restored.execute(
                "SELECT original_filename, checksum FROM assets_asset WHERE id=%s", (asset.pk,)
            ).fetchone()
            assert row == ("restore.jpg", asset.checksum)
            assert (
                restored.execute(
                    "SELECT count(*) FROM users_user WHERE id=%s", (editor.pk,)
                ).fetchone()[0]
                == 1
            )
        with pytest.raises(ValidationError):
            restore_backup(key=run.key, database=target_database, media_target=target_media)
    finally:
        # Remove only the unique isolated database successfully created by this test.
        assert target_database.startswith("mams_restore_pytest_")
        with psycopg.connect(
            host=db["HOST"],
            port=db["PORT"],
            dbname=db["NAME"],
            user=db["USER"],
            password=db["PASSWORD"],
            autocommit=True,
        ) as operator:
            operator.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(target_database))
            )
    assert Asset.objects.get(pk=asset.pk).checksum == asset.checksum
    assert (settings.MEDIA_ROOT / "restore.jpg").read_bytes() == content


@pytest.mark.django_db
def test_backup_failure_is_reported_without_deleting_sources(backup_environment, settings):
    original = settings.MEDIA_ROOT / "retain.bin"
    original.write_bytes(b"keep")
    with patch("apps.security.backup.pg_command", side_effect=OSError("sensitive internal error")):
        with pytest.raises(ValidationError) as error:
            create_backup()
    assert "sensitive internal error" not in str(error.value)
    assert original.read_bytes() == b"keep"
    assert BackupRun.objects.get().state == "failed"


@pytest.mark.django_db
def test_missing_referenced_original_fails_snapshot(backup_environment, editor):
    Asset.objects.create(
        original_filename="missing.jpg",
        media_type="image",
        uploaded_by=editor,
        storage_key="missing.jpg",
        checksum="a" * 64,
        size_bytes=10,
    )

    def fake_dump(binary, arguments, database):
        Path(arguments[arguments.index("--file") + 1]).write_bytes(
            b"isolated fake dump for missing-media branch"
        )

    with patch("apps.security.backup.pg_command", side_effect=fake_dump):
        with pytest.raises(ValidationError):
            create_backup()
    assert BackupRun.objects.get().state == "failed"


def test_invalid_or_recursive_destination_rejected(backup_environment, settings):
    settings.BACKUP_ROOT = str(settings.MEDIA_ROOT / "nested")
    Path(settings.BACKUP_ROOT).mkdir()
    with pytest.raises(ValidationError):
        root()
    settings.BACKUP_ROOT = ""
    with pytest.raises(ValidationError):
        root()


def test_manifest_tampering_and_traversal_rejected(tmp_path):
    dump = tmp_path / "database.dump"
    dump.write_bytes(b"test fixture")
    manifest = {
        "format": "mams-backup-v1",
        "files": {
            "database.dump": {"sha256": hashlib.sha256(b"different").hexdigest(), "size": 12}
        },
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValidationError):
        verify_snapshot(tmp_path)
    manifest["files"]["../outside"] = {"sha256": "a" * 64, "size": 1}
    manifest["files"]["database.dump"] = {
        "sha256": hashlib.sha256(b"test fixture").hexdigest(),
        "size": 12,
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValidationError):
        verify_snapshot(tmp_path)


@pytest.mark.django_db
def test_retention_removes_only_old_managed_snapshot_and_keeps_latest(backup_environment, settings):
    def snapshot(age):
        run = BackupRun.objects.create(state="complete")
        run.key = "backup_" + run.pk.hex
        run.save()
        BackupRun.objects.filter(pk=run.pk).update(created_at=timezone.now() - timedelta(days=age))
        directory = Path(settings.BACKUP_ROOT) / run.key
        directory.mkdir()
        data = b"test snapshot dump"
        (directory / "database.dump").write_bytes(data)
        (directory / "manifest.json").write_text(
            json.dumps(
                {
                    "format": "mams-backup-v1",
                    "files": {
                        "database.dump": {
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "size": len(data),
                        }
                    },
                }
            )
        )
        return run, directory

    older, directory = snapshot(40)
    latest, retained = snapshot(35)
    unrelated = Path(settings.BACKUP_ROOT) / "operator-documents"
    unrelated.mkdir()
    assert (
        prune_backups() == 1 and not directory.exists() and retained.is_dir() and unrelated.is_dir()
    )
    older.refresh_from_db()
    assert older.state == "expired"


def test_restore_rejects_live_database_or_media(backup_environment, settings):
    with pytest.raises(ValidationError):
        restore_backup(
            key="backup_" + "a" * 32,
            database=settings.DATABASES["default"]["NAME"],
            media_target=settings.MEDIA_ROOT,
        )
