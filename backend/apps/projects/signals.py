from django.core.exceptions import ValidationError
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from .models import ProjectVersion


@receiver(m2m_changed, sender=ProjectVersion.assets.through)
def protect_submitted_assets(sender, instance, action, reverse, pk_set, **kwargs):
    if action not in ("pre_add", "pre_remove", "pre_clear"):
        return
    if reverse:
        versions = (
            ProjectVersion.objects.filter(pk__in=pk_set)
            if pk_set is not None
            else instance.versions.all()
        )
    else:
        versions = ProjectVersion.objects.filter(pk=instance.pk)
    if versions.filter(submitted_at__isnull=False).exists():
        raise ValidationError("Submitted version assets cannot be changed. Create a new version.")
