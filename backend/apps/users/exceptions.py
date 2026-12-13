from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, InterfaceError, OperationalError
from rest_framework.exceptions import APIException, NotAuthenticated, ValidationError
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    if isinstance(exc, (OperationalError, InterfaceError)):
        unavailable = APIException("The database is temporarily unavailable.")
        unavailable.status_code = 503
        exc = unavailable
    if isinstance(exc, ModelValidationError):
        exc = ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
    elif isinstance(exc, IntegrityError):
        exc = ValidationError(
            {"detail": "The update conflicts with an existing record or constraint."}
        )
    response = exception_handler(exc, context)
    if response is not None and isinstance(exc, NotAuthenticated):
        response.data["code"] = "not_authenticated"
    return response
