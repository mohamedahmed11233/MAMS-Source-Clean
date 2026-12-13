import http.cookiejar
import io
import json
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest
from PIL import Image

from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_real_http_upload_version_review_presentation(live_server, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    password = "Workflow-HTTP-test-password-924!"
    User.objects.create_user("workflow-http-admin", password=password, role="administrator")
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def call(path, data=None, token=None, raw=False, headers=None):
        headers = {
            "Connection": "close",
            "Content-Type": "application/octet-stream" if raw else "application/json",
            **(headers or {}),
        }
        if token:
            headers["X-CSRFToken"] = token
        body = data if raw else json.dumps(data).encode() if data is not None else None
        request = urllib.request.Request(
            live_server.url + "/api/" + path, data=body, headers=headers
        )
        try:
            response = client.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            return response.status, json.loads(content) if content else None

    _, session = call("auth/session/")
    _, login = call(
        "auth/login/",
        {"username": "workflow-http-admin", "password": password},
        session["csrfToken"],
    )
    token = login["csrfToken"]
    _, project = call("projects/", {"name": "HTTP workflow", "project_type": "one_time"}, token)
    image = io.BytesIO()
    Image.new("RGB", (32, 16), "blue").save(image, format="JPEG")
    content = image.getvalue()
    boundary = "mams-workflow-http-boundary"
    multipart = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            'filename="workflow.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
        ).encode()
        + content
        + f"\r\n--{boundary}--\r\n".encode()
    )
    with patch("apps.assets.tasks.process_asset.apply_async"):
        status, uploaded = call(
            "assets/upload/",
            multipart,
            token,
            raw=True,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
    assert status == 201
    _, version = call(
        "versions/",
        {
            "project": project["id"],
            "output_asset_id": uploaded["asset"]["id"],
            "changelog": "HTTP uploaded output",
        },
        token,
    )
    assert call(f"versions/{version['id']}/submit/", {"expected_revision": 0}, token)[0] == 200
    assert (
        call(
            f"versions/{version['id']}/review/",
            {"expected_revision": 1, "status": "approved", "comment": "Ready"},
            token,
        )[0]
        == 200
    )
    _, delivery = call(
        "deliveries/",
        {
            "version": version["id"],
            "recipient": "Internal leadership",
            "kind": "internal_presentation",
        },
        token,
    )
    assert call(f"deliveries/{delivery['id']}/complete/", {"expected_revision": 0}, token)[0] == 200
    _, summary = call(f"projects/{project['id']}/workflow/")
    assert (
        summary["presented_version"]["id"]
        == summary["latest_approved_version"]["id"]
        == version["id"]
    )
    assert summary["production_status"] == "planned"
    assert call("auth/logout/", {}, token)[0] == 204
    assert call("workflow-activities/")[0] == 403
