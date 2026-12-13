import hashlib
import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from apps.assets.models import Asset
from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_real_http_sensitive_access_grant_capabilities_and_revocation(
    live_server, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path
    payload = b"private HTTP original fixture"
    (tmp_path / "original.jpg").write_bytes(payload)
    password = "Security-HTTP-test-password-639!"
    admin = User.objects.create_user("security-http-admin", password=password, role="administrator")
    viewer = User.objects.create_user("security-http-viewer", password=password, role="viewer")
    asset = Asset.objects.create(
        original_filename="original.jpg",
        media_type="image",
        uploaded_by=admin,
        is_sensitive=True,
        storage_key="original.jpg",
        checksum=hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload),
    )

    def client():
        return urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def call(opener, path, body=None, token=None):
        headers = {"Connection": "close", "Content-Type": "application/json"}
        if token:
            headers["X-CSRFToken"] = token
        request = urllib.request.Request(
            live_server.url + "/api/" + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            response = opener.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            return response.status, json.loads(
                content
            ) if content and response.headers.get_content_type() == "application/json" else content

    def login(opener, username):
        _, session = call(opener, "auth/session/")
        status, result = call(
            opener,
            "auth/login/",
            {"username": username, "password": password},
            session["csrfToken"],
        )
        assert status == 200
        return result["csrfToken"]

    admin_client, viewer_client = client(), client()
    admin_token = login(admin_client, admin.username)
    viewer_token = login(viewer_client, viewer.username)
    assert call(viewer_client, f"assets/{asset.pk}/")[0] == 404
    policy = {
        "resource": "assets.asset",
        "object_id": asset.pk,
        "restricted": True,
        "grants": [{"user": viewer.pk, "can_view": True, "can_download": False}],
    }
    assert call(admin_client, "security/permissions/", policy, admin_token)[0] == 200
    status, metadata = call(viewer_client, f"assets/{asset.pk}/")
    assert status == 200 and metadata["download_url"] is None
    assert call(viewer_client, f"assets/{asset.pk}/download/")[0] == 404
    assert call(viewer_client, "security/permissions/", policy, viewer_token)[0] == 403
    policy["grants"][0]["can_download"] = True
    assert call(admin_client, "security/permissions/", policy, admin_token)[0] == 200
    assert call(viewer_client, f"assets/{asset.pk}/download/") == (200, payload)
    policy["grants"] = []
    assert call(admin_client, "security/permissions/", policy, admin_token)[0] == 200
    assert call(viewer_client, f"assets/{asset.pk}/")[0] == 404
