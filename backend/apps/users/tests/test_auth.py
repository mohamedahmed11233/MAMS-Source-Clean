import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient, APIRequestFactory

from apps.users.models import User
from apps.users.permissions import IsAdministrator, IsEditorOrAdministrator, IsRoleReadOnlyOrEditor
from apps.users.services import update_user

pytestmark = pytest.mark.django_db
PASSWORD = "Initial-safe-phrase-8347!"
NEW_PASSWORD = "Replacement-safe-phrase-9372!"


@pytest.fixture(autouse=True)
def fast_hashing(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    cache.clear()


@pytest.fixture
def viewer():
    return User.objects.create_user("viewer", password=PASSWORD)


@pytest.fixture
def administrator():
    return User.objects.create_user("admin", password=PASSWORD, role=User.Role.ADMINISTRATOR)


@pytest.fixture
def admin_client(administrator):
    client = APIClient()
    client.force_authenticate(administrator)
    return client


def session_client(user):
    client = APIClient(enforce_csrf_checks=True)
    token = client.get("/api/auth/session/").json()["csrfToken"]
    result = client.post(
        "/api/auth/login/",
        {"username": user.username, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert result.status_code == 200
    client.credentials(HTTP_X_CSRFTOKEN=result.json()["csrfToken"])
    return client


def test_anonymous_session_returns_csrf_and_no_user():
    response = APIClient().get("/api/auth/session/")
    assert response.status_code == 200
    assert response.json()["user"] is None
    assert response.json()["csrfToken"]
    assert "no-store" in response["Cache-Control"]
    assert response.cookies["csrftoken"]["httponly"]


def test_login_logout_and_session_cookie(viewer):
    client = session_client(viewer)
    assert client.cookies["sessionid"]["httponly"]
    assert client.get("/api/auth/profile/").json()["username"] == viewer.username
    assert client.get("/api/auth/session/").json()["user"]["role"] == "viewer"
    assert client.post("/api/auth/logout/").status_code == 204
    assert client.get("/api/auth/profile/").status_code == 403
    assert client.get("/api/auth/session/").json()["user"] is None


def test_login_requires_csrf_even_when_anonymous(viewer):
    response = APIClient(enforce_csrf_checks=True).post(
        "/api/auth/login/", {"username": viewer.username, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 403


def test_login_rejects_wrong_origin(viewer):
    client = APIClient(enforce_csrf_checks=True)
    token = client.get("/api/auth/session/").json()["csrfToken"]
    response = client.post(
        "/api/auth/login/",
        {"username": viewer.username, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
        HTTP_ORIGIN="https://evil.example",
    )
    assert response.status_code == 403


@pytest.mark.parametrize("username,password", [("missing", PASSWORD), ("viewer", "incorrect")])
def test_invalid_credentials_have_generic_error(viewer, username, password):
    response = APIClient().post("/api/auth/login/", {"username": username, "password": password})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid username or password."}


def test_deactivated_user_cannot_login_or_keep_session(viewer):
    client = session_client(viewer)
    viewer.is_active = False
    viewer.save()
    assert client.get("/api/auth/profile/").status_code == 403
    assert (
        APIClient()
        .post("/api/auth/login/", {"username": "viewer", "password": PASSWORD})
        .status_code
        == 400
    )


def test_login_throttled(viewer, settings):
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {"login": "2/min"},
    }
    # ScopedRateThrottle caches its rates at import; override its class rates explicitly.
    from unittest.mock import patch

    from rest_framework.throttling import ScopedRateThrottle

    with patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"login": "2/min"}):
        client = APIClient()
        for _ in range(2):
            assert (
                client.post(
                    "/api/auth/login/", {"username": "viewer", "password": "wrong"}
                ).status_code
                == 400
            )
        assert (
            client.post("/api/auth/login/", {"username": "viewer", "password": "wrong"}).status_code
            == 429
        )


@pytest.mark.parametrize("path", ["/api/auth/profile/", "/api/auth/password/", "/api/users/"])
def test_anonymous_protected_endpoints(path):
    client = APIClient()
    response = (
        client.post(path, {}, format="json") if path.endswith("password/") else client.get(path)
    )
    assert response.status_code == 403


def test_profile_update_and_no_password_leak(viewer):
    client = session_client(viewer)
    response = client.patch(
        "/api/auth/profile/", {"first_name": "أحمد", "email": "user@example.test"}
    )
    assert response.status_code == 200
    assert response.json()["first_name"] == "أحمد"
    assert "password" not in response.json()
    assert "is_superuser" not in response.json()


@pytest.mark.parametrize(
    "field,value",
    [
        ("role", "administrator"),
        ("is_staff", True),
        ("is_superuser", True),
        ("is_active", False),
        ("username", "new"),
    ],
)
def test_profile_cannot_change_privileged_fields(viewer, field, value):
    client = session_client(viewer)
    assert client.patch("/api/auth/profile/", {field: value}, format="json").status_code == 400
    viewer.refresh_from_db()
    assert viewer.role == User.Role.VIEWER and not viewer.is_superuser


def test_authenticated_mutations_require_csrf(viewer):
    client = session_client(viewer)
    client.credentials()
    assert client.patch("/api/auth/profile/", {"first_name": "bad"}).status_code == 403
    assert client.post("/api/auth/logout/").status_code == 403


def test_password_change_keeps_current_session_and_invalidates_other(viewer):
    first, second = session_client(viewer), session_client(viewer)
    result = first.post(
        "/api/auth/password/",
        {
            "old_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "new_password_confirm": NEW_PASSWORD,
        },
    )
    assert result.status_code == 200
    assert first.get("/api/auth/profile/").status_code == 200
    assert second.get("/api/auth/profile/").status_code == 403
    viewer.refresh_from_db()
    assert viewer.check_password(NEW_PASSWORD)
    assert not viewer.check_password(PASSWORD)


@pytest.mark.parametrize(
    "old,new,confirm",
    [
        ("wrong", NEW_PASSWORD, NEW_PASSWORD),
        (PASSWORD, "123", "123"),
        (PASSWORD, NEW_PASSWORD, "mismatch"),
    ],
)
def test_invalid_password_change_preserves_original(viewer, old, new, confirm):
    client = session_client(viewer)
    result = client.post(
        "/api/auth/password/",
        {"old_password": old, "new_password": new, "new_password_confirm": confirm},
    )
    assert result.status_code == 400
    viewer.refresh_from_db()
    assert viewer.check_password(PASSWORD)


@pytest.mark.parametrize("role", [User.Role.EDITOR, User.Role.VIEWER])
def test_non_admin_cannot_discover_or_mutate_users(viewer, administrator, role):
    viewer.role = role
    viewer.save()
    client = session_client(viewer)
    for method, path, payload in [
        ("get", "/api/users/", None),
        ("get", f"/api/users/{administrator.pk}/", None),
        ("patch", f"/api/users/{administrator.pk}/", {"role": "viewer"}),
        ("post", "/api/users/", {"username": "intruder", "password": PASSWORD}),
        (
            "post",
            f"/api/users/{administrator.pk}/password/",
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        ),
    ]:
        response = getattr(client, method)(path, payload, format="json")
        assert response.status_code == 403
    assert not User.objects.filter(username="intruder").exists()


def test_administrator_user_lifecycle(admin_client):
    response = admin_client.post(
        "/api/users/",
        {"username": "new-editor", "password": PASSWORD, "role": "editor"},
        format="json",
    )
    assert response.status_code == 201
    data = response.json()
    assert "password" not in data
    user = User.objects.get(pk=data["id"])
    assert user.check_password(PASSWORD)
    assert not user.is_staff
    assert (
        admin_client.patch(f"/api/users/{user.pk}/", {"role": "administrator"}).status_code == 200
    )
    user.refresh_from_db()
    assert user.is_staff
    assert admin_client.patch(f"/api/users/{user.pk}/", {"is_active": False}).status_code == 200
    listing = admin_client.get("/api/users/").json()
    assert listing["count"] == 2
    assert admin_client.delete(f"/api/users/{user.pk}/").status_code == 405


@pytest.mark.parametrize(
    "data",
    [
        {"username": "x"},
        {"username": "x", "password": "123"},
        {"username": "x", "password": PASSWORD, "role": "invalid"},
        {"username": "x", "password": PASSWORD, "is_superuser": True},
        [{"username": "x"}],
    ],
)
def test_admin_creation_validates_input(admin_client, data):
    response = admin_client.post("/api/users/", data, format="json")
    assert response.status_code == 400


def test_duplicate_username_and_invalid_email(admin_client, viewer):
    assert (
        admin_client.post("/api/users/", {"username": "viewer", "password": PASSWORD}).status_code
        == 400
    )
    assert admin_client.patch(f"/api/users/{viewer.pk}/", {"email": "bad"}).status_code == 400


def test_admin_reset_invalidates_sessions(admin_client, viewer):
    client = session_client(viewer)
    response = admin_client.post(
        f"/api/users/{viewer.pk}/password/",
        {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
    )
    assert response.status_code == 200
    assert client.get("/api/auth/profile/").status_code == 403
    viewer.refresh_from_db()
    assert viewer.check_password(NEW_PASSWORD)


def test_admin_cannot_self_demote_deactivate_or_reset(admin_client, administrator):
    for data in [{"role": "viewer"}, {"is_active": False}]:
        assert admin_client.patch(f"/api/users/{administrator.pk}/", data).status_code == 400
    assert (
        admin_client.post(
            f"/api/users/{administrator.pk}/password/",
            {"new_password": NEW_PASSWORD, "new_password_confirm": NEW_PASSWORD},
        ).status_code
        == 400
    )


def test_last_admin_guard_and_database_role_constraint(administrator, viewer):
    with pytest.raises(ValidationError) as error:
        update_user(actor=viewer, target_id=administrator.pk, data={"is_active": False})
    assert "active administrator" in str(error.value)
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=viewer.pk).update(role="invalid")


def test_superuser_bootstrap():
    user = User.objects.create_superuser("root", password=PASSWORD)
    assert user.role == "administrator" and user.is_staff and user.is_superuser
    with pytest.raises(ValueError):
        User.objects.create_superuser("invalid-root", password=PASSWORD, role="viewer")


@pytest.mark.parametrize(
    "role,admin,editor",
    [("administrator", True, True), ("editor", False, True), ("viewer", False, False)],
)
def test_reusable_backend_permission_matrix(viewer, role, admin, editor):
    viewer.role = role
    request = APIRequestFactory().post("/")
    request.user = viewer
    assert IsAdministrator().has_permission(request, None) is admin
    assert IsEditorOrAdministrator().has_permission(request, None) is editor
    assert IsRoleReadOnlyOrEditor().has_permission(request, None) is editor
    request.method = "GET"
    assert IsRoleReadOnlyOrEditor().has_permission(request, None)


def test_admin_backoffice_is_inspection_only(administrator, viewer):
    client = APIClient()
    client.force_login(administrator)
    assert client.get("/admin/users/user/").status_code == 200
    assert (
        client.post(f"/admin/users/user/{viewer.pk}/change/", {"is_superuser": True}).status_code
        == 403
    )


def test_login_rotates_csrf_secret_and_blocks_old_token(viewer):
    client = APIClient(enforce_csrf_checks=True)
    token = client.get("/api/auth/session/").json()["csrfToken"]
    original_cookie = client.cookies["csrftoken"].value
    result = client.post(
        "/api/auth/login/",
        {"username": viewer.username, "password": PASSWORD},
        HTTP_X_CSRFTOKEN=token,
    )
    assert result.status_code == 200
    assert client.cookies["csrftoken"].value != original_cookie
    assert client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=token).status_code == 403


def test_role_demotion_applies_to_existing_session(administrator, admin_client):
    other = User.objects.create_user("second-admin", password=PASSWORD, role="administrator")
    client = session_client(other)
    assert client.get("/api/users/").status_code == 200
    assert admin_client.patch(f"/api/users/{other.pk}/", {"role": "editor"}).status_code == 200
    assert client.get("/api/users/").status_code == 403
    assert client.get("/api/auth/profile/").json()["role"] == "editor"


def test_expired_session_response_has_machine_readable_code():
    result = APIClient().get("/api/auth/profile/")
    assert result.status_code == 403
    assert result.json()["code"] == "not_authenticated"


def test_admin_reset_weak_password_and_direct_password_update_rejected(admin_client, viewer):
    assert (
        admin_client.post(
            f"/api/users/{viewer.pk}/password/",
            {"new_password": "123", "new_password_confirm": "123"},
        ).status_code
        == 400
    )
    assert (
        admin_client.patch(f"/api/users/{viewer.pk}/", {"password": NEW_PASSWORD}).status_code
        == 400
    )
    viewer.refresh_from_db()
    assert viewer.check_password(PASSWORD)
