import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AccessPolicy(models.Model):
    resource = models.CharField(max_length=80)
    object_id = models.PositiveBigIntegerField()
    restricted = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["resource", "object_id"], name="access_policy_target_unique"
            )
        ]


class ObjectGrant(models.Model):
    policy = models.ForeignKey(AccessPolicy, on_delete=models.CASCADE, related_name="grants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    can_view = models.BooleanField(default=True)
    can_edit = models.BooleanField(default=False)
    can_download = models.BooleanField(default=False)
    can_preview = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["policy", "user"], name="object_grant_user_unique")
        ]


class AuditEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    correlation = models.UUIDField(default=uuid.uuid4, db_index=True)
    action = models.CharField(max_length=60)
    resource = models.CharField(max_length=100, blank=True)
    object_id = models.PositiveBigIntegerField(null=True)
    object_key = models.CharField(max_length=80, blank=True, db_index=True)
    status = models.PositiveSmallIntegerField(null=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["resource", "object_id", "created_at"], name="audit_target_date_idx"
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Audit records cannot be changed.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Audit records cannot be deleted.")


class RecycleEntry(models.Model):
    resource = models.CharField(max_length=80)
    object_id = models.PositiveBigIntegerField()
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    deleted_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    restored_at = models.DateTimeField(null=True)
    purged_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-deleted_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["resource", "object_id"],
                condition=models.Q(restored_at__isnull=True, purged_at__isnull=True),
                name="active_recycle_target_unique",
            )
        ]


class BackupRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    state = models.CharField(max_length=20, default="running")
    key = models.CharField(max_length=80, blank=True)
    error_code = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    manifest = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]


class StorageAlert(models.Model):
    key = models.CharField(max_length=160, unique=True)
    kind = models.CharField(max_length=30)
    percent = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
