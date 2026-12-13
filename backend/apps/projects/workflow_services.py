"""Explicit, transactional workflow commands; history never implies another state."""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.assets.models import Asset
from apps.assets.storage import MediaStore, StorageUnavailable, checksum
from apps.core.access import can_access, can_view_record, is_administrator
from apps.users.models import User

from .models import Delivery, Occurrence, Project, ProjectVersion, VersionReview, WorkflowActivity


class WorkflowConflict(APIException):
    status_code = 409
    default_detail = "The workflow changed. Reload before retrying."


def require_actor(actor, *, administrator=False):
    actor = User.objects.get(pk=actor.pk)
    if not actor.is_active or (
        not is_administrator(actor) and (administrator or actor.effective_role != "editor")
    ):
        raise PermissionDenied()
    return actor


def event(*, project, actor, action, occurrence=None, version=None, details=None):
    return WorkflowActivity.objects.create(
        project=project,
        occurrence=occurrence,
        version=version,
        actor=actor,
        action=action,
        details=details or {},
    )


def lock_project(project_id, actor):
    project = Project.objects.select_for_update().filter(pk=project_id).first()
    if project is None or not can_access(project, actor, "edit"):
        raise NotFound()
    return project


def scope_occurrence(project, occurrence_id):
    if project.project_type == "recurring_occasion" and not occurrence_id:
        raise ValidationError({"occurrence": "Select an occurrence for this recurring project."})
    if occurrence_id:
        occurrence = Occurrence.objects.filter(pk=occurrence_id, project=project).first()
        if occurrence is None:
            raise ValidationError({"occurrence": "Invalid occurrence for this project."})
        return occurrence
    return None


def lock_version(version_id, actor):
    project_id = (
        ProjectVersion.objects.filter(pk=version_id).values_list("project_id", flat=True).first()
    )
    if project_id is None:
        raise NotFound()
    project = lock_project(project_id, actor)
    return project, ProjectVersion.objects.select_for_update().get(pk=version_id, project=project)


def check_revision(record, expected):
    if record.workflow_revision != expected:
        raise WorkflowConflict()


def verified_output(version, actor, *, submitted=False):
    asset = Asset.objects.select_for_update().filter(pk=version.output_asset_id).first()
    if asset is None or not can_access(asset, actor, "download"):
        raise ValidationError({"output_asset": "A visible uploaded output is required."})
    if not asset.storage_key or not asset.checksum or asset.integrity_status == "invalid":
        raise ValidationError({"output_asset": "The output has no verified original."})
    try:
        current = checksum(MediaStore().path(asset.storage_key))
    except OSError as error:
        raise StorageUnavailable() from error
    expected = (
        (version.submitted_checksum, version.submitted_size_bytes)
        if submitted
        else (asset.checksum, asset.size_bytes)
    )
    if current != expected:
        raise ValidationError(
            {"output_asset": "Output integrity verification failed. No file was deleted."}
        )
    return asset


@transaction.atomic
def change_production(*, project_id, actor, status, expected_status, occurrence_id=None):
    actor = require_actor(actor)
    project = lock_project(project_id, actor)
    occurrence = scope_occurrence(project, occurrence_id)
    if occurrence:
        occurrence = Occurrence.objects.select_for_update().get(pk=occurrence.pk)
    target = occurrence or project
    if target.production_status != expected_status:
        raise WorkflowConflict()
    before = target.production_status
    if before != status:
        target.production_status = status
        target.save()
        event(
            project=project,
            occurrence=occurrence,
            actor=actor,
            action="production_changed",
            details={"from": before, "to": status},
        )
    return target


@transaction.atomic
def submit_version(*, version_id, actor, expected_revision):
    actor = require_actor(actor)
    project, version = lock_version(version_id, actor)
    check_revision(version, expected_revision)
    if version.submitted_at:
        raise WorkflowConflict(
            "This version was already submitted. Create a new version for changes."
        )
    if any(not can_view_record(asset, actor) for asset in version.assets.all()):
        raise PermissionDenied("Version content is not available for submission.")
    output = verified_output(version, actor)
    version.submitted_at = timezone.now()
    version.submitted_checksum = output.checksum
    version.submitted_size_bytes = output.size_bytes
    version.approval_status = "pending"
    version.workflow_revision += 1
    version.save()
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action="version_submitted",
    )
    return version


@transaction.atomic
def review_version(*, version_id, actor, status, comment, expected_revision):
    actor = require_actor(actor, administrator=True)
    project, version = lock_version(version_id, actor)
    check_revision(version, expected_revision)
    if not version.submitted_at:
        raise ValidationError("Submit the version before review.")
    if status == "pending":
        if version.approval_status == "pending":
            raise WorkflowConflict("This version is already pending review.")
    elif version.approval_status != "pending":
        raise WorkflowConflict("Reopen review before recording another decision.")
    if status == "approved":
        verified_output(version, actor, submitted=True)
    before = version.approval_status
    version.workflow_revision += 1
    review = VersionReview.objects.create(
        version=version,
        reviewer=actor,
        status=status,
        comment=comment,
        revision=version.workflow_revision,
    )
    version.approval_status = status
    version.current_review = review
    version.save()
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action="review_recorded",
        details={"from": before, "to": status, "review": review.pk},
    )
    return version


def require_approved(version):
    if (
        version.approval_status != "approved"
        or not version.current_review_id
        or version.current_review.status != "approved"
    ):
        raise ValidationError(
            "Official delivery requires the selected version to be currently approved."
        )


@transaction.atomic
def create_delivery(*, data, actor):
    actor = require_actor(actor)
    project, version = lock_version(data["version"].pk, actor)
    require_approved(version)
    verified_output(version, actor, submitted=True)
    delivery = Delivery.objects.create(
        **{**data, "version": version}, approval=version.current_review, created_by=actor
    )
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action="delivery_created",
        details={"delivery": delivery.pk, "kind": delivery.kind},
    )
    return delivery


@transaction.atomic
def finish_delivery(*, delivery_id, actor, status, expected_revision):
    actor = require_actor(actor)
    version_id = (
        Delivery.objects.filter(pk=delivery_id).values_list("version_id", flat=True).first()
    )
    if version_id is None:
        raise NotFound()
    project, version = lock_version(version_id, actor)
    delivery = Delivery.objects.select_for_update().get(pk=delivery_id)
    check_revision(delivery, expected_revision)
    if delivery.status != "pending":
        raise WorkflowConflict("This delivery is already closed.")
    if status == "delivered":
        require_approved(version)
        if delivery.approval_id != version.current_review_id:
            raise WorkflowConflict(
                "The approval changed. Cancel this delivery and create a new one."
            )
        verified_output(version, actor, submitted=True)
        delivery.delivered_at = timezone.now()
    delivery.status = status
    delivery.completed_by = actor
    delivery.workflow_revision += 1
    delivery.save()
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action=f"delivery_{status}",
        details={"delivery": delivery.pk, "kind": delivery.kind},
    )
    return delivery
