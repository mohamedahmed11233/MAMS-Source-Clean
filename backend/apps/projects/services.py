from django.db import transaction
from django.db.models import Max

from apps.core.records import save_record

from .models import Project, ProjectVersion
from .workflow_services import WorkflowConflict, event, lock_version, require_actor


@transaction.atomic
def create_version(*, data, actor):
    actor = require_actor(actor)
    # Lock the project so concurrent version creation cannot allocate the same number.
    project = Project.objects.select_for_update().get(pk=data["project"].pk)
    occurrence = data.get("occurrence")
    latest = (
        ProjectVersion.all_objects.filter(project=project, occurrence=occurrence).aggregate(
            value=Max("number")
        )["value"]
        or 0
    )
    version = save_record(
        model=ProjectVersion,
        data=data,
        actor=actor,
        defaults={"created_by": actor, "number": latest + 1},
    )
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action="version_created",
    )
    return version


@transaction.atomic
def update_version(*, instance, data, actor):
    actor = require_actor(actor)
    project, locked = lock_version(instance.pk, actor)
    if locked.submitted_at:
        raise WorkflowConflict("Submitted version content is immutable. Create a new version.")
    version = save_record(model=ProjectVersion, instance=locked, data=data, actor=actor)
    version.workflow_revision += 1
    version.save()
    event(
        project=project,
        occurrence=version.occurrence,
        version=version,
        actor=actor,
        action="version_updated",
    )
    return version
