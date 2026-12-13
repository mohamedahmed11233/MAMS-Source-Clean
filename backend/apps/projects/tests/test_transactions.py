from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import IntegrityError, connections

from apps.core.records import save_record
from apps.projects.models import Project, ProjectVersion
from apps.projects.services import create_version
from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_concurrent_version_creation_allocates_unique_numbers(project, editor):
    barrier = Barrier(2)

    def create():
        try:
            actor = User.objects.get(pk=editor.pk)
            target = Project.objects.get(pk=project.pk)
            barrier.wait(timeout=10)
            return create_version(data={"project": target}, actor=actor).number
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(create), pool.submit(create)]
        assert sorted(result.result(timeout=20) for result in futures) == [1, 2]
    assert ProjectVersion.objects.filter(project=project).count() == 2


@pytest.mark.django_db
def test_m2m_failure_rolls_back_scalar_changes(project, asset, editor):
    manager_class = type(project.assets)
    with patch.object(
        manager_class, "set", side_effect=IntegrityError("simulated relationship conflict")
    ):
        with pytest.raises(IntegrityError):
            save_record(
                model=Project,
                instance=project,
                data={"description": "must roll back", "assets": [asset]},
                actor=editor,
            )
    project.refresh_from_db()
    assert project.description == ""
    assert not project.assets.exists()
