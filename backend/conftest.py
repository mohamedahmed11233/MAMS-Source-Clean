from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.assets.models import Asset
from apps.projects.models import Occurrence, Project
from apps.users.models import User


@pytest.fixture
def editor():
    return User.objects.create_user("phase3-editor", role="editor")


@pytest.fixture
def administrator():
    return User.objects.create_user("phase3-admin", role="administrator")


@pytest.fixture
def viewer():
    return User.objects.create_user("phase3-viewer")


@pytest.fixture
def editor_client(editor):
    client = APIClient()
    client.force_authenticate(editor)
    return client


@pytest.fixture
def admin_client(administrator):
    client = APIClient()
    client.force_authenticate(administrator)
    return client


@pytest.fixture
def viewer_client(viewer):
    client = APIClient()
    client.force_authenticate(viewer)
    return client


@pytest.fixture
def project(editor):
    return Project.objects.create(name="Ongoing project", project_type="ongoing", created_by=editor)


@pytest.fixture
def recurring(editor):
    return Project.objects.create(
        name="Recurring visits", project_type="recurring_occasion", created_by=editor
    )


@pytest.fixture
def occurrence(recurring, editor):
    return Occurrence.objects.create(
        project=recurring, title="First visit", starts_at=timezone.now(), created_by=editor
    )


@pytest.fixture
def later_occurrence(recurring, editor):
    return Occurrence.objects.create(
        project=recurring,
        title="Later visit",
        starts_at=timezone.now() + timedelta(days=7),
        created_by=editor,
    )


@pytest.fixture
def asset(editor):
    return Asset.objects.create(
        original_filename="source.jpg", media_type="image", uploaded_by=editor
    )


@pytest.fixture
def private_asset(administrator):
    return Asset.objects.create(
        original_filename="restricted-source.jpg",
        media_type="image",
        uploaded_by=administrator,
        is_sensitive=True,
    )


@pytest.fixture
def private_project(administrator):
    return Project.objects.create(
        name="Restricted project",
        project_type="recurring_occasion",
        created_by=administrator,
        is_sensitive=True,
    )
