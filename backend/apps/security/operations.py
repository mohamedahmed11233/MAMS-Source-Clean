import shutil

from django.conf import settings
from django.utils import timezone

from .models import BackupRun, StorageAlert


def storage_status():
    from apps.assets.storage import MediaStore

    usage = shutil.disk_usage(MediaStore().root)
    percent = round(100 * usage.used / usage.total) if usage.total else 100
    if percent >= settings.STORAGE_ALERT_PERCENT:
        StorageAlert.objects.get_or_create(
            key=f"media:{timezone.localdate()}:{settings.STORAGE_ALERT_PERCENT}",
            defaults={"kind": "capacity", "percent": percent},
        )
    if not settings.BACKUP_ROOT:
        StorageAlert.objects.get_or_create(
            key=f"backup-unconfigured:{timezone.localdate()}",
            defaults={"kind": "backup_unconfigured", "percent": 0},
        )
    elif not BackupRun.objects.filter(
        state="complete", completed_at__gte=timezone.now() - timezone.timedelta(hours=26)
    ).exists():
        StorageAlert.objects.get_or_create(
            key=f"backup-stale:{timezone.localdate()}",
            defaults={"kind": "backup_stale", "percent": 0},
        )
    return {
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": percent,
        "threshold_percent": settings.STORAGE_ALERT_PERCENT,
        "backup_configured": bool(settings.BACKUP_ROOT),
        "backup_retention_days": settings.BACKUP_RETENTION_DAYS,
    }
