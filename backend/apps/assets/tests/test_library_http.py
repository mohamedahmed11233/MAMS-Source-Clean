import http.cookiejar
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from apps.assets.models import Asset, Tag
from apps.projects.models import Project
from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_real_http_session_search_details_related_and_logout(live_server):
    user = User.objects.create_user(
        "library-http", password="Library-HTTP-test-836!", role="viewer"
    )
    public = Asset.objects.create(
        original_filename="زيارة.jpg", notes="اجتماع المكتب", media_type="image", uploaded_by=user
    )
    linked = Asset.objects.create(
        original_filename="linked.jpg", media_type="image", uploaded_by=user
    )
    private = Asset.objects.create(
        original_filename="confidential.jpg",
        media_type="image",
        uploaded_by=user,
        is_sensitive=True,
    )
    tag = Tag.objects.create(name="hidden-label", is_sensitive=True)
    public.tags.add(tag)
    project = Project.objects.create(name="HTTP project", project_type="ongoing", created_by=user)
    project.assets.add(public, linked, private)
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def call(path, data=None, token=None):
        headers = {"Content-Type": "application/json", "Connection": "close"}
        if token:
            headers["X-CSRFToken"] = token
        request = urllib.request.Request(
            live_server.url + "/api/" + path,
            headers=headers,
            data=json.dumps(data).encode() if data is not None else None,
        )
        try:
            response = client.open(request, timeout=10)
        except urllib.error.HTTPError as failure:
            response = failure
        with response:
            body = response.read()
            return response.status, json.loads(body) if body else None

    assert call("assets/")[0] == 403
    _, session = call("auth/session/")
    status, login = call(
        "auth/login/",
        {"username": user.username, "password": "Library-HTTP-test-836!"},
        session["csrfToken"],
    )
    assert status == 200
    status, result = call(
        "assets/?" + urllib.parse.urlencode({"q": "اجتماع", "project": project.pk})
    )
    assert status == 200 and [item["id"] for item in result["results"]] == [public.pk]
    assert call("assets/?q=hidden-label")[1]["count"] == 0
    status, detail = call(f"assets/{public.pk}/")
    assert status == 200 and detail["tag_labels"] == []
    assert detail["projects"][0]["id"] == project.pk
    assert call(f"assets/{public.pk}/related/")[1]["results"][0]["id"] == linked.pk
    assert call("library/options/?kind=tag")[1]["count"] == 0
    assert call("auth/logout/", {}, login["csrfToken"])[0] == 204
    assert call(f"assets/{public.pk}/")[0] == 403
