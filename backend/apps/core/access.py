from django.db.models import Q

from apps.users.models import User

from .models import related


def is_administrator(user):
    return bool(
        user.is_authenticated and user.is_active and user.effective_role == User.Role.ADMINISTRATOR
    )


def visible_classified(queryset, user, capability="view"):
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if is_administrator(user):
        return queryset
    from apps.security.models import AccessPolicy, ObjectGrant

    policies = AccessPolicy.objects.filter(resource=queryset.model._meta.label_lower)
    grants = ObjectGrant.objects.filter(policy__in=policies, user=user, can_view=True)
    if capability != "view":
        grants = grants.filter(**{f"can_{capability}": True})
    return queryset.filter(
        (
            Q(is_sensitive=False)
            & ~Q(pk__in=policies.filter(restricted=True).values("object_id"))
            & ~Q(pk__in=policies.filter(grants__user=user).values("object_id"))
        )
        | Q(pk__in=grants.values("policy__object_id"))
    )


def visible_projects(queryset, user, prefix="project__"):
    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    from apps.projects.models import Project

    queryset = queryset.filter(
        **{prefix[:-2] + "__in": visible_classified(Project.objects.all(), user)}
    )
    return active_ancestors(queryset)


def active_ancestors(queryset):
    def conditions(model, prefix="", depth=0):
        result = Q()
        if depth > 3:
            return result
        for name in ("project", "occurrence", "version"):
            try:
                field = model._meta.get_field(name)
            except Exception:
                continue
            if field.is_relation:
                path = prefix + name + "__"
                result &= Q(**{path + "deleted_at__isnull": True})
                result &= conditions(field.related_model, path, depth + 1)
        return result

    return queryset.filter(conditions(queryset.model))


def policy_cache(user):
    from apps.security.context import request_context
    from apps.security.models import AccessPolicy, ObjectGrant

    request = request_context.get()
    cache = getattr(request, "acl_cache", None)
    if cache is None:
        policies = {
            (row.resource, row.object_id): row.restricted for row in AccessPolicy.objects.all()
        }
        grants = {
            (row.policy.resource, row.policy.object_id): row
            for row in ObjectGrant.objects.filter(user=user).select_related("policy")
        }
        cache = policies, grants
        if request is not None:
            request.acl_cache = cache
    return cache


def can_access(record, user, capability="view"):
    if (
        record is None
        or not user.is_authenticated
        or not user.is_active
        or getattr(record, "deleted_at", None)
    ):
        return False
    if hasattr(record, "is_sensitive"):
        if is_administrator(user):
            return True
        policies, grants = policy_cache(user)
        key = (record._meta.label_lower, record.pk)
        grant = grants.get(key)
        if grant:
            return grant.can_view and (capability == "view" or getattr(grant, f"can_{capability}"))
        return not record.is_sensitive and not policies.get(key, False)
    for name in ("project", "occurrence", "version"):
        parent = related(record, name) if hasattr(type(record), name) else None
        if parent is not None and not can_access(parent, user, capability):
            return False
    return True


def can_view_record(record, user):
    return can_access(record, user)
