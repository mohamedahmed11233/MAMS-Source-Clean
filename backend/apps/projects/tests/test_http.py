import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_authenticated_core_http_flow(live_server):
    password = "Local-HTTP-test-password-9724!"
    User.objects.create_user("http-editor", password=password, role="editor")
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    base = live_server.url + "/api/"

    def call(path, method="GET", data=None, token=None, if_match=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-CSRFToken"] = token
        if if_match:
            headers["If-Match"] = if_match
        request = urllib.request.Request(
            base + path,
            method=method,
            headers=headers,
            data=json.dumps(data).encode() if data is not None else None,
        )
        try:
            response = client.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read()
            return response.status, json.loads(body) if body else None

    status, session = call("auth/session/")
    assert status == 200 and session["user"] is None
    status, logged_in = call(
        "auth/login/",
        "POST",
        {"username": "http-editor", "password": password},
        session["csrfToken"],
    )
    assert status == 200
    token = logged_in["csrfToken"]
    status, project = call(
        "projects/", "POST", {"name": "HTTP project", "project_type": "one_time"}, token
    )
    assert status == 201
    status, asset = call(
        "assets/", "POST", {"original_filename": "http-source.jpg", "media_type": "image"}, token
    )
    assert status == 201
    status, linked = call(
        f"projects/{project['id']}/",
        "PATCH",
        {"asset_ids": [asset["id"]]},
        token,
        if_match=project["asset_links_revision"],
    )
    assert status == 200 and linked["assets"] == [asset["id"]]
    status, version = call(
        "versions/", "POST", {"project": project["id"], "asset_ids": [asset["id"]]}, token
    )
    assert status == 201 and version["number"] == 1
    assert call("users/")[0] == 403
    assert call(f"projects/{project['id']}/", "DELETE", token=token)[0] == 204
    assert call(f"projects/{project['id']}/")[0] == 404
    assert call("auth/logout/", "POST", {}, token)[0] == 204
    assert call("projects/")[0] == 403
