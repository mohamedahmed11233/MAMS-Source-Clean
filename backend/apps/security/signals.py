from django.db import connection
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver

from .context import write_audit


def tracked(sender):
    return (
        sender._meta.app_label in {"assets", "projects", "users", "security"}
        and sender._meta.label_lower != "security.auditevent"
    )


@receiver(pre_save)
def capture_changed_fields(sender, instance, raw=False, **kwargs):
    if raw or not tracked(sender) or instance._state.adding:
        return
    fields = [field.attname for field in sender._meta.concrete_fields]
    previous = sender._base_manager.filter(pk=instance.pk).values(*fields).first()
    instance._audit_fields = [
        name
        for name in fields
        if previous is not None and previous[name] != getattr(instance, name)
    ]


@receiver(post_save)
def audit_save(sender, instance, created, raw=False, **kwargs):
    if not raw and tracked(sender):
        write_audit(
            "record_created" if created else "record_updated",
            sender._meta.label_lower,
            instance.pk,
            details={"fields": getattr(instance, "_audit_fields", [])},
        )


@receiver(post_delete)
def audit_delete(sender, instance, **kwargs):
    if tracked(sender):
        write_audit(
            "record_purged",
            sender._meta.label_lower,
            instance.pk,
        )


@receiver(m2m_changed)
def audit_links(sender, instance, action, **kwargs):
    if tracked(type(instance)) and action.startswith("pre_"):
        from .barrier import LOCK_KEY

        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock_shared(%s)", [LOCK_KEY])
    if tracked(type(instance)) and action in {"post_add", "post_remove", "post_clear"}:
        write_audit("relationships_" + action[5:], instance._meta.label_lower, instance.pk)
