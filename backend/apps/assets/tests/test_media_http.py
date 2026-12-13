import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from apps.assets.tasks import process_once
from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_real_http_chunk_upload_and_private_range_download(live_server, image_bytes):
    User.objects.create_user("media-http", password="Media-HTTP-password-8341!", role="editor")
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    base = live_server.url + "/api/"

    def call(path, method="GET", data=None, token=None, raw=False, extra=None):
        headers = {
            "Content-Type": "application/octet-stream" if raw else "application/json",
            **(extra or {}),
        }
        if token:
            headers["X-CSRFToken"] = token
        request = urllib.request.Request(
            base + path,
            method=method,
            headers=headers,
            data=data if raw else json.dumps(data).encode() if data is not None else None,
        )
        try:
            response = client.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            body = (
                json.loads(content)
                if response.headers.get_content_type() == "application/json" and content
                else content
            )
            return response.status, body

    _, session = call("auth/session/")
    status, login = call(
        "auth/login/",
        "POST",
        {"username": "media-http", "password": "Media-HTTP-password-8341!"},
        session["csrfToken"],
    )
    assert status == 200
    token = login["csrfToken"]
    status, upload = call(
        "uploads/", "POST", {"filename": "http.jpg", "size": len(image_bytes)}, token
    )
    assert status == 201
    url = f"uploads/{upload['id']}/"
    assert call(url, "PATCH", image_bytes, token, raw=True, extra={"Upload-Offset": "0"})[0] == 200
    status, result = call(url + "complete/", "POST", {}, token)
    assert status == 200
    asset_id = result["asset"]["id"]
    assert process_once(asset_id) == "ready"
    status, fragment = call(f"assets/{asset_id}/download/", extra={"Range": "bytes=0-9"})
    assert status == 206 and fragment == image_bytes[:10]
    status, preview = call(f"assets/{asset_id}/preview/")
    assert status == 200 and preview.startswith(b"\xff\xd8")
    assert call("auth/logout/", "POST", {}, token)[0] == 204
    assert call(f"assets/{asset_id}/download/")[0] == 403
