from unittest.mock import MagicMock, patch

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.core.services.health import dependency_status


def test_liveness_without_dependencies():
    response = APIClient().get("/api/health/live/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "mams-api"}


@pytest.mark.parametrize(
    "checks,code,status",
    [
        ({"database": "ok", "redis": "ok"}, 200, "ok"),
        ({"database": "unavailable", "redis": "ok"}, 503, "degraded"),
        ({"database": "ok", "redis": "unavailable"}, 503, "degraded"),
        ({"database": "unavailable", "redis": "unavailable"}, 503, "degraded"),
    ],
)
def test_readiness_response(checks, code, status):
    with patch("apps.core.views.dependency_status", return_value=checks):
        response = APIClient().get("/api/health/ready/")
    assert response.status_code == code
    assert response.json() == {"status": status, "checks": checks}


def test_health_rejects_mutation():
    assert APIClient().post("/api/health/live/").status_code == 405
    assert APIClient().post("/api/health/ready/").status_code == 405


def test_checks_success():
    db = MagicMock()
    with (
        patch("apps.core.services.health.connections", {"default": db}),
        patch("apps.core.services.health.Redis.from_url") as redis,
    ):
        redis.return_value.__enter__.return_value.ping.return_value = True
        assert dependency_status() == {"database": "ok", "redis": "ok"}
        db.cursor.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT 1")


@pytest.mark.parametrize("database_fails,redis_fails", [(True, False), (False, True), (True, True)])
def test_checks_sanitize_failures(database_fails, redis_fails):
    db = MagicMock()
    if database_fails:
        db.cursor.side_effect = RuntimeError("secret NAS password")
    with (
        patch("apps.core.services.health.connections", {"default": db}),
        patch("apps.core.services.health.Redis.from_url") as redis,
    ):
        if redis_fails:
            redis.side_effect = RuntimeError("private redis://password@nas")
        result = dependency_status()
    assert result["database"] == ("unavailable" if database_fails else "ok")
    assert result["redis"] == ("unavailable" if redis_fails else "ok")
    assert "password" not in str(result)


def test_api_defaults_closed_and_no_public_media():
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]
    assert APIClient().get("/media/private.jpg").status_code == 404
    assert APIClient().get("/admin/").status_code == 302


def test_custom_user_is_configured():
    from django.contrib.auth import get_user_model

    assert get_user_model()._meta.label == "users.User"


def test_smoke_task():
    from apps.core.tasks import ping

    assert ping.run() == {"status": "ok", "service": "mams-worker"}


@pytest.mark.integration
@pytest.mark.django_db
def test_real_dependencies():
    assert dependency_status() == {"database": "ok", "redis": "ok"}


@pytest.mark.integration
def test_real_worker():
    from apps.core.tasks import ping

    result = ping.delay()
    assert result.get(timeout=20) == {"status": "ok", "service": "mams-worker"}
