from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from .models import User


def validate_new_password(value, user):
    try:
        password_validation.validate_password(value, user=user)
    except DjangoValidationError as error:
        raise ValidationError({"new_password": error.messages}) from error


@transaction.atomic
def create_user(data):
    data = dict(data)
    password = data.pop("password")
    try:
        return User.objects.create_user(password=password, **data)
    except IntegrityError as error:
        raise ValidationError(
            {"username": "Unable to create account with these values."}
        ) from error


@transaction.atomic
def update_user(*, actor, target_id, data):
    # Always acquire active-administrator locks in PK order to serialize demotions.
    list(
        User.objects.select_for_update()
        .filter(is_active=True)
        .filter(Q(role=User.Role.ADMINISTRATOR) | Q(is_superuser=True))
        .order_by("pk")
    )
    user = User.objects.select_for_update().get(pk=target_id)
    role = data.get("role", user.role)
    active = data.get("is_active", user.is_active)
    if actor.pk == user.pk and (not active or role != user.role):
        raise ValidationError(
            {"detail": "Use another administrator to change your role or deactivate you."}
        )
    losing_admin = (
        user.is_active
        and user.effective_role == User.Role.ADMINISTRATOR
        and (not active or (role != User.Role.ADMINISTRATOR and not user.is_superuser))
    )
    if (
        losing_admin
        and not User.objects.filter(is_active=True)
        .exclude(pk=user.pk)
        .filter(Q(role=User.Role.ADMINISTRATOR) | Q(is_superuser=True))
        .exists()
    ):
        raise ValidationError({"detail": "At least one active administrator must remain."})
    if user.is_superuser and role != User.Role.ADMINISTRATOR:
        raise ValidationError({"role": "A superuser must retain the Administrator role."})
    for key, value in data.items():
        setattr(user, key, value)
    try:
        user.save()
    except IntegrityError as error:
        raise ValidationError({"username": "Unable to save account with these values."}) from error
    return user


@transaction.atomic
def change_password(*, user_id, new_password, old_password=None):
    user = User.objects.select_for_update().get(pk=user_id)
    if old_password is not None and not user.check_password(old_password):
        raise ValidationError({"old_password": "The current password is incorrect."})
    validate_new_password(new_password, user)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    password_validation.password_changed(new_password, user)
    return user
