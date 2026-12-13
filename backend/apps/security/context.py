import uuid
from contextvars import ContextVar

request_context = ContextVar("mams_request", default=None)


def write_audit(action, resource="", object_id=None, status=None, details=None, actor=None):
    from .models import AuditEvent

    request = request_context.get()
    if actor is None and request is not None:
        actor = getattr(request, "user", None)
    actor = actor if actor is not None and actor.is_authenticated else None
    # Payloads, search strings, filenames, passwords, tokens and raw paths are never logged.
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        resource=resource,
        object_id=object_id if isinstance(object_id, int) else None,
        object_key=str(object_id) if object_id is not None else "",
        status=status,
        details=details or {},
        correlation=getattr(request, "audit_correlation", uuid.uuid4()),
    )
