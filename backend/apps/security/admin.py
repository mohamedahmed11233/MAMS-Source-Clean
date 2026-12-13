from django.contrib import admin

from apps.core.admin import CoreInspectionAdmin

from .models import AccessPolicy, AuditEvent, BackupRun, ObjectGrant, RecycleEntry, StorageAlert

admin.site.register(
    [AccessPolicy, ObjectGrant, AuditEvent, BackupRun, RecycleEntry, StorageAlert],
    CoreInspectionAdmin,
)
