import uuid

from django.db import DatabaseError
from django.http import JsonResponse

from .barrier import media_barrier
from .context import request_context, write_audit


class SecurityAuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.audit_correlation = uuid.uuid4()
        request.acl_cache = None
        token = request_context.set(request)
        try:
            if (
                request.path.startswith("/api/")
                and not request.path.startswith("/api/health/")
                and request.method
                not in (
                    "GET",
                    "HEAD",
                    "OPTIONS",
                )
            ):
                try:
                    with media_barrier():
                        response = self.get_response(request)
                except DatabaseError:
                    return JsonResponse(
                        {"detail": "The database is temporarily unavailable."}, status=503
                    )
            else:
                response = self.get_response(request)
            if request.path.startswith("/api/") and not request.path.startswith("/api/health/"):
                match = request.resolver_match
                resource = match.view_name if match else "unresolved"
                raw_id = match.kwargs.get("pk") if match else None
                object_id = (
                    int(raw_id)
                    if isinstance(raw_id, str) and raw_id.isdigit() and len(raw_id) < 19
                    else None
                )
                try:
                    write_audit(
                        "http_" + request.method.lower(), resource, object_id, response.status_code
                    )
                except DatabaseError:
                    if response.status_code >= 500:
                        return response
                    return JsonResponse(
                        {"detail": "The audit database is temporarily unavailable."}, status=503
                    )
                response["Cache-Control"] = "private, no-store"
                response["X-Content-Type-Options"] = "nosniff"
            return response
        finally:
            request_context.reset(token)
