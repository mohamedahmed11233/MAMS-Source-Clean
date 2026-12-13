import http.cookiejar
import json
import urllib.error
import urllib.request

import pytest

from apps.users.models import User


@pytest.mark.django_db(transaction=True)
def test_real_http_schedule_generate_calendar_logout(live_server):
    password = "Calendar-HTTP-test-password-573!"
    User.objects.create_user("calendar-http", password=password, role="editor")
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def call(path, body=None, token=None):
        headers = {"Connection": "close", "Content-Type": "application/json"}
        if token:
            headers["X-CSRFToken"] = token
        request = urllib.request.Request(
            live_server.url + "/api/" + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            response = client.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            data = response.read()
            return response.status, json.loads(data) if data else None

    _, session = call("auth/session/")
    _, login = call(
        "auth/login/", {"username": "calendar-http", "password": password}, session["csrfToken"]
    )
    token = login["csrfToken"]
    _, project = call(
        "projects/", {"name": "Recurring HTTP", "project_type": "recurring_occasion"}, token
    )
    status, schedule = call(
        "schedules/",
        {
            "project": project["id"],
            "frequency": "weekly",
            "day_of_week": 4,
            "start_date": "2026-11-01",
            "starts_time": "10:00",
        },
        token,
    )
    assert status == 201
    assert (
        call(
            f"schedules/{schedule['id']}/generate/",
            {"start": "2026-11-01", "end": "2026-11-30"},
            token,
        )[0]
        == 200
    )
    status, calendar = call("calendar/?start=2026-11-01&end=2026-11-30")
    assert status == 200 and calendar["count"] == 4
    assert {item["kind"] for item in calendar["results"]} == {"occurrence"}
    assert call("notifications/")[0] == 200
    assert call("auth/logout/", {}, token)[0] == 204
    assert call("calendar/?start=2026-11-01&end=2026-11-30")[0] == 403
