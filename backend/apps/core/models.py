import uuid

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import connection, models, transaction


class ActiveQuerySet(models.QuerySet):
    def update(self, **kwargs):
        from apps.security.barrier import LOCK_KEY
        from apps.security.context import write_audit

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock_shared(%s)", [LOCK_KEY])
            ids = list(self.values_list("pk", flat=True))
            count = super().update(**kwargs)
            if count:
                write_audit(
                    "bulk_updated",
                    self.model._meta.label_lower,
                    details={"ids": [str(value) for value in ids], "fields": sorted(kwargs)},
                )
            return count


class ActiveManager(models.Manager.from_queryset(ActiveQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class ValidatedModel(models.Model):
    """Apply model validation for normal saves, not just API serializer writes."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    objects = ActiveManager()
    all_objects = models.Manager()
    immutable_fields = ()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from apps.security.barrier import LOCK_KEY

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock_shared(%s)", [LOCK_KEY])
            self.full_clean()
            return super().save(*args, **kwargs)

    def clean(self):
        if self.pk and self.immutable_fields:
            old = type(self).objects.filter(pk=self.pk).values(*self.immutable_fields).first()
            if old:
                changed = [
                    name for name in self.immutable_fields if old[name] != getattr(self, name)
                ]
                if changed:
                    raise ValidationError(
                        {name: "This identity field cannot be changed." for name in changed}
                    )


class ClassifiedModel(ValidatedModel):
    is_sensitive = models.BooleanField(default=False, db_index=True)

    class Meta:
        abstract = True


def validate_nonblank(value):
    if not value.strip():
        raise ValidationError("This value must contain non-whitespace text.")


def related(instance, name):
    try:
        return getattr(instance, name)
    except (ObjectDoesNotExist, ValueError, TypeError):
        return None


class DashboardLayout(models.Model):
    """One shared dashboard configuration, edited through the guarded API."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    settings = models.JSONField(default=dict)
    revision = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class LoginMedia(models.Model):
    """Dedicated, explicitly public login artwork; never an archive asset."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=1024)
    mime = models.CharField(max_length=80)
    media_type = models.CharField(max_length=10)
    size_bytes = models.PositiveBigIntegerField()
    position = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "created_at", "id"]
