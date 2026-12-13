from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .backup import create_backup, prune_backups
from .barrier import media_barrier
from .models import BackupRun
from .operations import storage_status
from .recycle import purge_expired


@shared_task(ignore_result=True, soft_time_limit=3500, time_limit=3600)
def backup_now(actor_id):
    from apps.core.access import is_administrator
    from apps.users.models import User

    from .context import write_audit

    actor = User.objects.filter(pk=actor_id).first()
    if actor is None or not is_administrator(actor):
        return {"state": "denied"}
    run = create_backup()
    write_audit("backup_manual_completed", "security.backuprun", run.pk, actor=actor)
    return {"state": run.state}


@shared_task(ignore_result=True, soft_time_limit=3500, time_limit=3600)
def protection_tick():
    # One exclusive lock serializes concurrent daily snapshots and retention sweeps.
    with media_barrier(exclusive=True):
        BackupRun.objects.filter(
            state="running", created_at__lt=timezone.now() - timezone.timedelta(hours=1)
        ).update(state="failed", error_code="interrupted", completed_at=timezone.now())
        state = storage_status()
        today = timezone.localdate()
        if (
            settings.BACKUP_ROOT
            and not BackupRun.objects.filter(state="complete", completed_at__date=today).exists()
        ):
            create_backup()
            prune_backups()
        purged = purge_expired()
    return {"purged": purged, "storage": state}
