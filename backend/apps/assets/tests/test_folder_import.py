import hashlib
import os
import subprocess
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.assets import folder_import as jobs
from apps.assets import import_plan as engine
from apps.assets.models import Asset, AssetSourcePath, ImportJob
from apps.projects.models import Occurrence, Project
from apps.users.models import User

pytestmark = pytest.mark.django_db
BASE = "/api/folder-import/"


@pytest.fixture
def source(tmp_path, settings, image_bytes, monkeypatch):
    root = tmp_path / "WF-TEST-ROOT"
    folder = root / "WF-TEST مشروع" / "WF-TEST مناسبة"
    folder.mkdir(parents=True)
    (folder / "WF-TEST أصل.jpg").write_bytes(image_bytes)
    (folder / "WF-TEST مرفوض.txt").write_bytes(b"WF-TEST")
    settings.MEDIA_IMPORT_ROOTS = {"wf-test": str(root)}
    settings.FOLDER_IMPORT_WORKSPACE = tmp_path / "private-import"
    queued = []
    monkeypatch.setattr(
        jobs.run_folder_import, "apply_async", lambda args, **kw: queued.append(args)
    )
    return root, folder, queued


def start(client, source, **extra):
    root, folder, _ = source
    response = client.post(
        BASE,
        {
            "root_alias": "wf-test",
            "subpath": folder.relative_to(root).as_posix(),
            **extra,
        },
        format="json",
    )
    assert response.status_code == 202, response.json()
    return f"{BASE}{response.json()['id']}/"


def run(client, url, source):
    args = source[2].pop(0)
    jobs.run_folder_import(*args)
    return client.get(url).json()


def approve(client, url, job, **fields):
    changes = {
        "action": "import",
        "create_project": "true",
        "occurrence_date": "2025-03-23",
        "occurrence_title": "WF-TEST مراجعة",
        "notes": "WF-TEST ملاحظات",
        **fields,
    }
    response = client.patch(
        url + "review/",
        {
            "revision": job["revision"],
            "edits": [{"index": 0, "changes": changes}],
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    return response.json()


def verify(client, url, job, source, *, create_tags=False):
    response = client.post(
        url + "validate-plan/",
        {
            "revision": job["revision"],
            "create_missing_tags": create_tags,
        },
        format="json",
    )
    assert response.status_code == 202, response.json()
    return run(client, url, source)


def confirm(client, url, job, confirmed=True):
    return client.post(
        url + "apply/",
        {
            "revision": job["revision"],
            "validation_id": job["validated_token"],
            "confirmed": confirmed,
        },
        format="json",
    )


def test_root_browser_and_owner_boundaries(admin_client, editor_client, source):
    root, folder, _ = source
    assert admin_client.get(BASE + "roots/").json() == {"roots": ["wf-test"]}
    assert str(root) not in admin_client.get(BASE + "roots/").content.decode()
    response = admin_client.get(BASE + "directories/", {"root_alias": "wf-test"})
    assert response.json()["results"] == [{"name": folder.parent.name, "path": folder.parent.name}]
    assert response.json()["parent"] is None
    for root_alias, subpath in (("wrong", ""), ("wf-test", "../"), ("wf-test", str(folder))):
        assert (
            admin_client.get(
                BASE + "directories/",
                {
                    "root_alias": root_alias,
                    "subpath": subpath,
                },
            ).status_code
            == 400
        )
    url = start(admin_client, source)
    assert editor_client.get(BASE + "roots/").status_code == 403
    assert editor_client.get(url + "export-plan/").status_code == 403
    assert editor_client.post(BASE, {}, format="json").status_code == 403
    owner = admin_client.handler._force_user
    other = User.objects.create_user("WF-TEST other admin", role="administrator")
    admin_client.force_authenticate(other)
    assert admin_client.get(url).status_code == 404
    assert admin_client.get(url + "review/").status_code == 404
    assert admin_client.get(url + "results/").status_code == 404
    assert admin_client.get(BASE).json()["count"] == 0
    admin_client.force_authenticate(owner)
    assert admin_client.get(BASE).json()["count"] == 1
    assert (
        admin_client.post(
            BASE, {"root_alias": "wf-test", "actor": other.username}, format="json"
        ).status_code
        == 400
    )


def test_browse_blocks_symlinks_and_workspace_overlap(admin_client, source, settings):
    root, _, _ = source
    outside = root.parent / "WF-TEST outside"
    outside.mkdir()
    link = root / "WF-TEST linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("The filesystem does not allow symlinks.")
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True
        )
    assert (
        admin_client.get(
            BASE + "directories/", {"root_alias": "wf-test", "subpath": link.name}
        ).status_code
        == 400
    )
    assert link.name not in str(
        admin_client.get(BASE + "directories/", {"root_alias": "wf-test"}).json()
    )
    settings.FOLDER_IMPORT_WORKSPACE = root / "WF-TEST artifacts"
    assert admin_client.post(BASE, {"root_alias": "wf-test"}, format="json").status_code == 400
    assert not settings.FOLDER_IMPORT_WORKSPACE.exists()
    settings.MEDIA_ROOT = root / "WF-TEST managed"
    assert admin_client.get(BASE + "directories/", {"root_alias": "wf-test"}).status_code == 400


def test_scan_review_validate_apply_and_retry(
    admin_client, viewer_client, source, settings, monkeypatch
):
    root, folder, queued = source
    original = folder / "WF-TEST أصل.jpg"
    checksum = hashlib.sha256(original.read_bytes()).hexdigest()
    url = start(
        admin_client,
        source,
        hashed=True,
        mapping={
            "rules": [
                {"pattern": "مشروع", "project_type": "recurring_occasion", "sensitive": True},
            ]
        },
    )
    assert admin_client.get(url).json()["status"] == "queued"
    assert not ImportJob.objects.exists()
    args = queued.pop()
    with CaptureQueriesContext(connection) as queries:
        jobs.run_folder_import(*args)
    assert not any(
        query["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for query in queries
    )
    assert not settings.MEDIA_ROOT.exists()
    assert not ImportJob.objects.exists() and not Asset.objects.exists()
    job = admin_client.get(url).json()
    assert job["status"] == "review" and job["summary"]["supported"] == 1
    assert job["summary"]["rejected"] == 1 and job["summary"]["expected_duplicates"] == 0
    row = admin_client.get(url + "review/").json()["results"][0]
    assert "inventory_sha256" not in row
    assert row["sensitive"] == "true"
    bad = admin_client.patch(
        url + "review/",
        {
            "revision": 1,
            "edits": [{"index": 0, "changes": {"folder_path": "elsewhere"}}],
        },
        format="json",
    )
    assert bad.status_code == 400
    job = approve(admin_client, url, job, tags="WF-TEST وسم")
    assert (
        admin_client.get(url + "review/", {"action": "import", "sensitive": "true"}).json()["count"]
        == 1
    )
    assert admin_client.get(url + "review/", {"action": "skip"}).json()["count"] == 0
    assert admin_client.get(url + "export-plan/").content.startswith(b"\xef\xbb\xbf")
    assert verify(admin_client, url, job, source)["status"] == "failed"  # Tag is missing.
    job = verify(admin_client, url, job, source, create_tags=True)
    assert job["status"] == "validated"
    assert job["confirmation"]["sensitive"] == 1
    assert job["confirmation"]["new_tags"] == ["WF-TEST وسم"]
    assert job["confirmation"]["projects"][0]["new"]
    assert job["confirmation"]["occurrences"][0]["new"]
    assert not Project.objects.exists() and not Asset.objects.exists()
    assert confirm(admin_client, url, job, False).status_code == 400
    assert confirm(admin_client, url, job).status_code == 202
    assert confirm(admin_client, url, job).status_code == 202
    assert len(queued) == 1

    def failed_provenance(*args):
        assert jobs.read_job(job["id"])["progress"]["stage"] == "relationships"
        raise RuntimeError()

    with monkeypatch.context() as patch:
        patch.setattr(engine, "save_source_path", failed_provenance)
        job = run(admin_client, url, source)
    assert job["status"] == "complete_with_issues" and job["progress"]["partial"] == 1
    assert job["progress"]["processed_directories"] == 1
    expected = admin_client.get(url + "results/", {"status": "partial", "q": "أصل"}).json()[
        "results"
    ][0]
    assert expected["asset_id"] and "provenance" in expected["reason"]
    assert ImportJob.objects.get().owner_id == admin_client.handler._force_user.pk
    asset = Asset.objects.get()
    assert asset.is_sensitive and not asset.occurrences.exists()
    assert viewer_client.get(f"/api/assets/{asset.pk}/").status_code == 404
    rejected = admin_client.get(url + "results/", {"status": "rejected"}).json()["results"][0]
    assert (
        admin_client.post(
            url + "retry/",
            {"request_id": uuid4(), "files": [rejected["relative_path"]]},
            format="json",
        ).status_code
        == 400
    )
    request_id = str(uuid4())
    retry = {"request_id": request_id, "files": [expected["relative_path"]]}
    assert admin_client.post(url + "retry/", retry, format="json").status_code == 202
    assert admin_client.post(url + "retry/", retry, format="json").status_code == 202
    job = run(admin_client, url, source)
    assert job["attempt"] == 2 and job["progress"]["partial"] == 0
    assert (
        Asset.objects.count() == AssetSourcePath.objects.count() == Occurrence.objects.count() == 1
    )
    assert Occurrence.objects.get().assets.get() == asset
    assert set(asset.tags.values_list("name", flat=True)) == {"WF-TEST وسم"}
    assert (
        admin_client.get(url + "results/", {"attempt": 1, "status": "partial"}).json()["count"] == 1
    )
    assert admin_client.get(url + "results/", {"status": "matched"}).json()["count"] == 1
    assert admin_client.get(url + "export-results/").content.startswith(b"\xef\xbb\xbf")
    assert hashlib.sha256(original.read_bytes()).hexdigest() == checksum
    assert str(root) not in str(job)
    assert workspace_paths(settings.FOLDER_IMPORT_WORKSPACE) >= {
        "job.json",
        "review.json",
        "results-1.csv",
        "results-2.csv",
    }


def workspace_paths(path):
    return {item.name for item in path.rglob("*") if item.is_file()}


def test_inventory_and_insufficient_space_block_writes(admin_client, source, monkeypatch):
    url = start(admin_client, source)
    job = approve(admin_client, url, run(admin_client, url, source))
    with monkeypatch.context() as patch:
        patch.setattr(engine, "available_space", lambda path: 0)
        failed = verify(admin_client, url, job, source)
    assert failed["status"] == "failed" and "Insufficient storage" in failed["error"]
    validated = verify(admin_client, url, job, source)
    (source[1] / "WF-TEST جديد.txt").write_text("WF-TEST", encoding="utf-8")
    assert confirm(admin_client, url, validated).status_code == 202
    failed = run(admin_client, url, source)
    assert failed["status"] == "failed" and "Source files changed" in failed["error"]
    assert (
        not Project.objects.exists()
        and not ImportJob.objects.exists()
        and not Asset.objects.exists()
    )


def test_queue_failure_and_revoked_actor(admin_client, source, monkeypatch):
    def fail(**kwargs):
        raise OSError()

    with monkeypatch.context() as patch:
        patch.setattr(jobs.run_folder_import, "apply_async", fail)
        url = start(admin_client, source)
    assert admin_client.get(url).json()["status"] == "queue_failed"
    assert (
        admin_client.post(url + "retry/", {"request_id": str(uuid4())}, format="json").status_code
        == 202
    )
    args = source[2].pop()
    actor = admin_client.handler._force_user
    User.objects.filter(pk=actor.pk).update(is_active=False)
    jobs.run_folder_import(*args)
    assert jobs.read_job(args[0])["status"] == "failed"
    assert not ImportJob.objects.exists()
