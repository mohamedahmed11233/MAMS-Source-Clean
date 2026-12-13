from datetime import timedelta

from django.apps import apps
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.access import can_access, is_administrator

from .barrier import media_barrier
from .context import write_audit
from .models import AccessPolicy, RecycleEntry

ALLOWED = {
    "assets.asset",
    "assets.category",
    "assets.tag",
    "projects.project",
    "projects.occurrence",
    "projects.projectversion",
    "projects.assignment",
    "projects.visitor",
    "projects.recurringschedule",
}


def model_for(resource):
    if resource not in ALLOWED:
        raise ValidationError("Unsupported recycle resource.")
    return apps.get_model(resource)


@transaction.atomic
def trash(instance, actor):
    if instance._meta.label_lower not in ALLOWED or not can_access(instance, actor, "edit"):
        raise PermissionDenied()
    if instance._meta.label_lower in ("assets.category", "assets.tag") and not is_administrator(
        actor
    ):
        raise PermissionDenied()
    instance = type(instance).objects.select_for_update().get(pk=instance.pk)
    instant = timezone.now()
    instance.deleted_at = instant
    # Do not alter frozen version content or immutable workflow history.
    instance.save(update_fields=["deleted_at", "updated_at"])
    RecycleEntry.objects.create(
        resource=instance._meta.label_lower,
        object_id=instance.pk,
        deleted_by=actor,
        deleted_at=instant,
        expires_at=instant + timedelta(days=30),
    )
    write_audit("recycled", instance._meta.label_lower, instance.pk, actor=actor)


@transaction.atomic
def restore(entry_id, actor):
    if not is_administrator(actor):
        raise PermissionDenied()
    entry = (
        RecycleEntry.objects.select_for_update()
        .filter(pk=entry_id, restored_at__isnull=True, purged_at__isnull=True)
        .first()
    )
    if entry is None:
        raise NotFound()
    model = model_for(entry.resource)
    instance = model.all_objects.select_for_update().get(pk=entry.object_id)
    model.all_objects.filter(pk=instance.pk).update(deleted_at=None)
    entry.restored_at = timezone.now()
    entry.save()
    write_audit("restored", entry.resource, entry.object_id, actor=actor)
    return instance


def purge_expired(now=None):
    from apps.assets.models import Asset
    from apps.assets.storage import MediaStore

    now = now or timezone.now()
    count = 0
    for reference in RecycleEntry.objects.filter(
        expires_at__lte=now, restored_at__isnull=True, purged_at__isnull=True
    ):
        with media_barrier(), transaction.atomic():
            entry = RecycleEntry.objects.select_for_update().get(pk=reference.pk)
            if entry.restored_at or entry.purged_at:
                continue
            model = model_for(entry.resource)
            if entry.resource == "projects.projectversion":
                # Version identities/numbers remain reserved for accountable history.
                continue
            instance = model.all_objects.filter(
                pk=entry.object_id, deleted_at__isnull=False
            ).first()
            if instance is None:
                continue

            # Preserve references, including links from other recycled objects and history.
            def referenced(field):
                if field.many_to_many:
                    return field.through.objects.filter(
                        **{field.field.m2m_reverse_field_name(): instance.pk}
                    ).exists()
                if field.one_to_many:
                    manager = getattr(
                        field.related_model, "all_objects", field.related_model._base_manager
                    )
                    return manager.filter(**{field.field.name: instance.pk}).exists()
                return False

            if any(referenced(field) for field in model._meta.related_objects):
                continue
            keys = []
            if model is Asset:
                keys = [
                    value
                    for value in (
                        instance.storage_key,
                        instance.thumbnail_key,
                        instance.preview_key,
                    )
                    if value
                ]
                if any(
                    Asset.all_objects.exclude(pk=instance.pk).filter(**{field: key}).exists()
                    for key in keys
                    for field in ("storage_key", "thumbnail_key", "preview_key")
                ):
                    continue
                try:
                    paths = [MediaStore().path(key) for key in keys]
                except Exception:
                    continue
            else:
                paths = []
            try:
                instance.delete()
            except ProtectedError:
                continue
            AccessPolicy.objects.filter(resource=entry.resource, object_id=entry.object_id).delete()
            entry.purged_at = now
            entry.save()
            write_audit("recycle_purged", entry.resource, entry.object_id)

            def remove_owned(paths=paths, resource=entry.resource, object_id=entry.object_id):
                for path in paths:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        write_audit("purge_file_cleanup_failed", resource, object_id)

            transaction.on_commit(remove_owned)
            count += 1
    return count
