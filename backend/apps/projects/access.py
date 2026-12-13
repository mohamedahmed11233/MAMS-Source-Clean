from django.db.models import Q

from apps.core.access import active_ancestors, visible_classified, visible_projects

from .models import Assignment, Occurrence, Project, ProjectVersion, RecurringSchedule, Visitor


def occurrences_for(user):
    return visible_projects(
        Occurrence.objects.select_related("project", "previous_occurrence", "final_asset"), user
    )


def versions_for(user):
    return visible_projects(
        ProjectVersion.objects.select_related(
            "project", "occurrence", "output_asset", "created_by"
        ),
        user,
    )


def schedules_for(user):
    return visible_projects(RecurringSchedule.objects.select_related("project"), user)


def visitors_for(user):
    return visible_projects(
        Visitor.objects.select_related("occurrence__project"), user, "occurrence__project__"
    )


def assignments_for(user):
    query = Assignment.objects.select_related(
        "project", "occurrence__project", "version__project", "user"
    )
    if not user.is_authenticated or not user.is_active:
        return query.none()
    projects = visible_classified(Project.objects.all(), user)
    return active_ancestors(
        query.filter(
            Q(project__in=projects)
            | Q(occurrence__project__in=projects)
            | Q(version__project__in=projects)
        )
    )
