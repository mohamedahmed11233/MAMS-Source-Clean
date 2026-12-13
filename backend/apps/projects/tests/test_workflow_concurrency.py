import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections

from apps.assets.models import Asset
from apps.projects.models import Delivery, ProjectVersion, VersionReview
from apps.projects.services import create_version
from apps.projects.workflow_services import (
    WorkflowConflict,
    create_delivery,
    finish_delivery,
    review_version,
    submit_version,
)
from apps.users.models import User


@pytest.fixture
def submitted(settings, tmp_path, project, editor):
    settings.MEDIA_ROOT = tmp_path
    content = b"isolated workflow concurrency output"
    (tmp_path / "test.mp4").write_bytes(content)
    output = Asset.objects.create(
        original_filename="test.mp4",
        media_type="video",
        storage_key="test.mp4",
        uploaded_by=editor,
        checksum=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
    )
    version = create_version(data={"project": project, "output_asset": output}, actor=editor)
    return submit_version(version_id=version.pk, actor=editor, expected_revision=0)


@pytest.mark.django_db(transaction=True)
def test_concurrent_reviews_only_one_decision_commits(submitted, administrator):
    barrier = Barrier(2)

    def decide(status):
        try:
            actor = User.objects.get(pk=administrator.pk)
            barrier.wait(timeout=10)
            try:
                review_version(
                    version_id=submitted.pk,
                    actor=actor,
                    status=status,
                    comment="",
                    expected_revision=1,
                )
                return "committed"
            except WorkflowConflict:
                return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(decide, status) for status in ("approved", "rejected")]
        assert sorted(future.result(timeout=20) for future in futures) == ["committed", "conflict"]
    assert VersionReview.objects.filter(version=submitted).count() == 1


@pytest.mark.django_db(transaction=True)
def test_duplicate_completion_only_one_presentation_commits(submitted, administrator, editor):
    review_version(
        version_id=submitted.pk,
        actor=administrator,
        status="approved",
        comment="",
        expected_revision=1,
    )
    delivery = create_delivery(
        data={"version": submitted, "recipient": "Leadership", "kind": "internal_presentation"},
        actor=editor,
    )
    barrier = Barrier(2)

    def complete():
        try:
            actor = User.objects.get(pk=editor.pk)
            barrier.wait(timeout=10)
            try:
                finish_delivery(
                    delivery_id=delivery.pk, actor=actor, status="delivered", expected_revision=0
                )
                return "committed"
            except WorkflowConflict:
                return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(complete) for _ in range(2)]
        assert sorted(future.result(timeout=20) for future in futures) == ["committed", "conflict"]
    assert Delivery.objects.get(pk=delivery.pk).status == "delivered"
    assert ProjectVersion.objects.get(pk=submitted.pk).workflow_revision == 2
