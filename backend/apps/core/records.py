from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from .access import can_access, can_view_record, is_administrator


@transaction.atomic
def save_record(
    *, model, data, actor, instance=None, defaults=None, check_locked=None, preserve_hidden=False
):
    """Validate and save scalar/many-to-many updates as one transaction."""
    data = dict(data)
    if instance is not None:
        instance = model.objects.select_for_update().get(pk=instance.pk)
        if not can_access(instance, actor, "edit"):
            raise NotFound()
        if check_locked is not None:
            check_locked(instance)
    else:
        instance = model(**(defaults or {}))
    many = {}
    for name in list(data):
        if model._meta.get_field(name).many_to_many:
            many[name] = data.pop(name)
    for name, value in data.items():
        field = model._meta.get_field(name)
        if field.is_relation and value is not None:
            value = type(value).objects.get(pk=value.pk)
            if not can_view_record(value, actor):
                raise ValidationError({name: "Invalid relationship."})
            if name in ("project", "occurrence", "version") and not can_access(
                value, actor, "edit"
            ):
                raise PermissionDenied("This parent is read-only.")
        if not is_administrator(actor) and field.is_relation and instance.pk:
            previous = getattr(instance, name, None)
            if previous is not None and not can_view_record(previous, actor) and previous != value:
                raise PermissionDenied("This relationship cannot be changed.")
        setattr(instance, name, value)
    instance.save()
    for name, values in many.items():
        relation = getattr(instance, name)
        values = list(values)
        if values:
            values = list(type(values[0]).objects.filter(pk__in=[value.pk for value in values]))
            if any(not can_view_record(value, actor) for value in values):
                raise ValidationError({name: "Invalid relationship."})
        if preserve_hidden or not is_administrator(actor):
            # Keep hidden links that an editor could not include in their submitted list.
            field = model._meta.get_field(name)
            prior_ids = relation.through.objects.filter(
                **{field.m2m_field_name(): instance.pk}
            ).values_list(field.m2m_reverse_field_name(), flat=True)
            values = list(values) + [
                item
                for item in field.related_model.all_objects.filter(pk__in=prior_ids)
                if not can_view_record(item, actor)
            ]
        relation.set(values)
    return instance
