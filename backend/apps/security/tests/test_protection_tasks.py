from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest
from django.db import connections
from django.utils import timezone

from apps.security.barrier import media_barrier
from apps.security.models import BackupRun
from apps.security.tasks import backup_now, protection_tick


@pytest.mark.django_db(transaction=True)
def test_backup_exclusive_barrier_waits_for_inflight_media_writer():
    entered, release, backup_acquired = Event(), Event(), Event()

    def writer():
        try:
            with media_barrier():
                entered.set()
                assert release.wait(10)
        finally:
            connections.close_all()

    def snapshot():
        try:
            with media_barrier(exclusive=True):
                backup_acquired.set()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(writer)
        assert entered.wait(10)
        second = pool.submit(snapshot)
        try:
            assert not backup_acquired.wait(0.2)
        finally:
            release.set()
        first.result(timeout=10)
        second.result(timeout=10)
    assert backup_acquired.is_set()


@pytest.mark.django_db
def test_scheduled_protection_runs_daily_backup_once(settings, tmp_path, administrator):
    settings.BACKUP_ROOT = str(tmp_path)

    def successful_snapshot():
        return BackupRun.objects.create(state="complete", completed_at=timezone.now())

    with (
        patch("apps.security.tasks.create_backup", side_effect=successful_snapshot) as backup,
        patch("apps.security.tasks.prune_backups"),
        patch("apps.security.tasks.storage_status", return_value={}),
        patch("apps.security.tasks.purge_expired", return_value=0),
    ):
        protection_tick()
        protection_tick()
        assert backup.call_count == 1
        assert backup_now(administrator.pk)["state"] == "complete"
    assert backup.call_count == 2  # Manual requests always create a fresh snapshot.


@pytest.mark.django_db
def test_unconfigured_backup_still_monitors_and_recycles(settings, editor):
    settings.BACKUP_ROOT = ""
    with (
        patch("apps.security.tasks.create_backup") as backup,
        patch("apps.security.tasks.storage_status", return_value={}),
        patch("apps.security.tasks.purge_expired", return_value=2),
    ):
        assert protection_tick()["purged"] == 2
        assert backup_now(editor.pk)["state"] == "denied"
    backup.assert_not_called()
