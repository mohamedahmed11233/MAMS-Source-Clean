import csv
import hashlib
import io
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from io import StringIO
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections
from PIL import Image

from apps.assets import import_plan
from apps.assets.models import Asset, AssetSourcePath, ImportJob, Tag
from apps.projects.models import Occurrence, Project, RecurringSchedule

pytestmark = pytest.mark.django_db


@pytest.fixture
def tree(tmp_path, settings):
    root = tmp_path / "WF-TEST-ROOT"
    root.mkdir()
    settings.MEDIA_IMPORT_ROOTS = {"wf-test": str(root)}
    settings.TIME_ZONE = "Africa/Cairo"
    return root


def jpeg(day=None, color=(100, 32, 80)):
    output = io.BytesIO()
    options = {}
    if day:
        exif = Image.Exif()
        exif[306] = f"2025:01:{day:02d} 12:01:00"
        options["exif"] = exif
    Image.new("RGB", (16, 12), color).save(output, format="JPEG", **options)
    return output.getvalue()


def put(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def read_csv(path):
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_plan(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, import_plan.PLAN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def plan(root, actor, *, name="WF-TEST-plan.csv", **options):
    output = root.parent / name
    stdout = StringIO()
    call_command(
        "plan_import", root="wf-test", actor=actor.username, out=output, stdout=stdout, **options
    )
    return output, read_csv(output), stdout.getvalue()


def approve(row, **values):
    row.update(action="import", create_project="true", **values)


def apply(path, actor, *, suffix="1", expect_errors=False, **options):
    result = path.parent / f"WF-TEST-results-{suffix}.csv"
    parameters = dict(
        root="wf-test", plan=path, actor=actor.username, out=result, stdout=StringIO(), **options
    )
    if expect_errors:
        with pytest.raises(CommandError, match="Some files or rows"):
            call_command("apply_import", **parameters)
    else:
        call_command("apply_import", **parameters)
    return read_csv(result)


@pytest.mark.parametrize(
    ("value", "expected", "warning"),
    [
        ("WF-TEST بتاريخ ٢٩-٠١-٢٠٢٥", date(2025, 1, 29), ""),
        ("WF-TEST بتاريخ ۰۸/۰۳/۲۰۲۵", date(2025, 3, 8), "Ambiguous"),
        ("WF-TEST 2025-01-28", date(2025, 1, 28), ""),
        ("WF-TEST 31.02.2025", None, "Invalid"),
        ("WF-TEST 2025-08-08 و2025-08-17", None, "Multiple"),
        ("WF-TEST بدون تاريخ", None, "No date"),
    ],
)
def test_folder_dates(value, expected, warning):
    actual, reason = import_plan.folder_date(value)
    assert actual == expected
    assert reason.startswith(warning) if warning else reason == ""


def test_scan_round_trip_and_zero_writes(tree, administrator, settings):
    from django.test.utils import CaptureQueriesContext

    folder = "WF-TEST مرور على الخط/WF-TEST العلامة الدولية ٩١"
    original = jpeg(9)
    first = put(tree, f"{folder}/WF-TEST أصلي.jpg", original)
    second = put(tree, f"{folder}/WF-TEST خال.jpg", jpeg())
    third = put(tree, f"{folder}/WF-TEST آخر.jpg", jpeg(10))
    put(tree, f"{folder}/WF-TEST فارغ.jpg", b"")
    put(tree, f"{folder}/WF-TEST ملف.txt", b"unsupported")
    put(tree, "WF-TEST مرور على الخط/WF-TEST زيارة ثانية/نهائي/WF-TEST مطابق.jpg", original)
    mapping = tree.parent / "WF-TEST-rules.json"
    mapping.write_text(
        '{"rules":[{"pattern":"مرور","project_name":"WF-TEST المرور","sensitive":true}]}',
        encoding="utf-8",
    )
    before = snapshot(tree)
    with CaptureQueriesContext(connection) as queries:
        _, rows, summary = plan(tree, administrator, mapping=mapping, hash=True)
    assert all(query["sql"].lstrip().upper().startswith("SELECT") for query in queries)
    assert not Asset.objects.exists() and not ImportJob.objects.exists()
    assert not settings.MEDIA_ROOT.exists()
    assert snapshot(tree) == before
    assert len(rows) == 2 and all(row["sensitive"] == "true" for row in rows)
    scanned = next(row for row in rows if row["folder_path"] == folder)
    assert scanned["project_name"] == "WF-TEST المرور" and scanned["tags"] == "علامة 91"
    assert scanned["occurrence_date"] == "" and scanned["date_source"] == "capture_range"
    assert "mixed" in scanned["review_reason"] or "mixes" in scanned["review_reason"]
    assert "without capture metadata" in scanned["review_reason"]
    assert scanned["supported_count"] == "3" and scanned["rejected_count"] == "2"
    assert "WF-TEST أصلي.jpg" in scanned["original_filenames"]
    assert int(scanned["bytes"]) == sum(path.stat().st_size for path in first.parent.iterdir())
    assert sum(int(row["expected_duplicates"]) for row in rows) == 1
    assert "نهائي" in next(row for row in rows if row != scanned)["tags"]
    assert (
        f"copy_bytes={sum(path.stat().st_size for path in (first, second, third)) + len(original)}"
        in summary
    )


def test_scan_permissions_outputs_and_subpaths(tree, administrator, editor, settings):
    put(tree, "WF-TEST فرعي/WF-TEST ملف.jpg", jpeg())
    _, rows, _ = plan(tree, administrator, subpath="WF-TEST فرعي")
    assert rows[0]["folder_path"] == "WF-TEST فرعي"
    settings.MEDIA_ROOT.mkdir()
    for destination in (tree / "WF-TEST.csv", settings.MEDIA_ROOT / "WF-TEST.csv"):
        with pytest.raises(CommandError, match="outside"):
            call_command(
                "plan_import", root="wf-test", actor=administrator.username, out=destination
            )
    for subpath in ("../", str(tree.parent), "WF-TEST فرعي/../"):
        with pytest.raises(CommandError, match="approved source directory"):
            plan(tree, administrator, subpath=subpath)
    for username in (editor.username, "WF-TEST Missing"):
        with pytest.raises(CommandError, match="Administrator"):
            call_command("plan_import", root="wf-test", actor=username, out=tree.parent / "new.csv")


def test_scan_reports_colliding_unicode_folders(tree, administrator):
    put(tree, "WF-TEST café/WF-TEST 1.jpg", jpeg())
    decomposed = tree / "WF-TEST cafe\u0301"
    if decomposed.exists():
        pytest.skip("The volume normalizes both names to the same path.")
    put(tree, f"{decomposed.name}/WF-TEST 2.jpg", jpeg())
    _, rows, _ = plan(tree, administrator)
    assert len(rows) == 2
    assert all(row["action"] == "reject" and "collision" in row["rejected_reasons"] for row in rows)


def test_links_or_junctions_are_never_followed(tree, administrator):
    outside = tree.parent / "WF-TEST-OUTSIDE"
    put(outside, "WF-TEST external.jpg", jpeg())
    link = tree / "WF-TEST link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("The filesystem does not permit symlinks.")
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True
        )
    with pytest.raises(CommandError, match="approved source directory"):
        plan(tree, administrator, subpath=link.name)
    put(tree, "WF-TEST local/WF-TEST local.jpg", jpeg())
    path, rows, _ = plan(tree, administrator)
    assert any("symlink or junction" in row["rejected_reasons"] for row in rows)
    row = next(row for row in rows if row["folder_path"] == "WF-TEST local")
    approve(row, folder_path=link.name)
    write_plan(path, [row])
    results = apply(path, administrator, expect_errors=True)
    assert "symlink or junction" in results[0]["reason"]
    assert not Asset.objects.exists()


def test_full_apply_reuse_scope_provenance_and_api(
    tree, administrator, admin_client, editor_client, settings
):
    names = [
        "WF-TEST الغداء/WF-TEST بتاريخ ٢٣-٠٣-٢٠٢٥/WF-TEST ضيافة.jpg",
        "WF-TEST الغداء/WF-TEST بتاريخ ٣٠-٠٣-٢٠٢٥/final/WF-TEST نسخة.jpg",
        "WF-TEST مبنى/WF-TEST مرحلة/نهائي/WF-TEST مطابق.jpg",
        "WF-TEST آخر/WF-TEST مقيّد.jpg",
    ]
    for relative in names:
        put(tree, relative, jpeg(9))
    before = snapshot(tree)
    path, rows, _ = plan(tree, administrator, hash=True)
    for row in rows:
        if "الغداء" in row["folder_path"]:
            assert row["project_type"] == "recurring_occasion"
            approve(row, notes="WF-TEST import notes")
        else:
            approve(
                row,
                project_name="WF-TEST مبنى" if "مبنى" in row["folder_path"] else "WF-TEST آخر",
                project_type="ongoing",
                occurrence_title="",
                occurrence_date="",
                sensitive="true" if "آخر" in row["folder_path"] else "false",
                notes="WF-TEST import notes",
            )
    write_plan(path, rows)
    results = apply(path, administrator, create_missing_tags=True)
    assert sorted(row["status"] for row in results) == [
        "imported",
        "imported",
        "matched",
        "matched",
    ]
    ordinary = Asset.objects.get(is_sensitive=False)
    restricted = Asset.objects.get(is_sensitive=True)
    assert ordinary.notes == restricted.notes == "WF-TEST import notes"
    assert ordinary.projects.get().name == "WF-TEST مبنى"
    assert ordinary.occurrences.count() == 2
    assert restricted.projects.get().name == "WF-TEST آخر"
    assert not RecurringSchedule.objects.exists()
    zone = ZoneInfo(settings.TIME_ZONE)
    assert list(ordinary.occurrences.order_by("starts_at").values_list("starts_at", flat=True)) == [
        datetime.combine(date(2025, 3, day), time.min, tzinfo=zone) for day in (23, 30)
    ]
    assert list(ordinary.tags.values_list("name", flat=True)) == ["نهائي"]
    first_jobs = list(
        AssetSourcePath.objects.order_by("pk").values_list("import_job_id", flat=True)
    )
    assert set(ordinary.source_paths.values_list("relative_path", flat=True)) == set(names[:3])
    assert snapshot(tree) == before
    for row in rows:
        row["notes"] = "WF-TEST overwrite attempt"
        row["create_project"] = "false"
    write_plan(path, rows)
    second = apply(path, administrator, suffix="repeat")
    assert {row["status"] for row in second} == {"already_completed"}
    assert Asset.objects.count() == 2 and AssetSourcePath.objects.count() == 4
    assert (
        list(AssetSourcePath.objects.order_by("pk").values_list("import_job_id", flat=True))
        == first_jobs
    )
    ordinary.refresh_from_db()
    assert ordinary.notes == "WF-TEST import notes"
    assert ordinary.capture_date is None  # Capture date is populated only by the media worker.
    detail = f"/api/assets/{ordinary.pk}/"
    assert {
        source["relative_path"] for source in admin_client.get(detail).json()["source_paths"]
    } == set(names[:3])
    assert "source_paths" not in editor_client.get(detail).json()
    assert "source_paths" not in admin_client.get("/api/assets/").json()["results"][0]


def test_apply_validates_rows_and_isolates_changes(tree, administrator):
    for number in range(5):
        put(tree, f"WF-TEST Folder {number}/WF-TEST {number}.jpg", jpeg(color=(20, 80, number)))
    path, rows, _ = plan(tree, administrator, hash=True)
    for row in rows:
        approve(row)
    rows[0]["folder_path"] = "../WF-TEST-OUTSIDE"
    rows[1]["project_type"] = "unknown"
    changed = tree / rows[2]["folder_path"] / "WF-TEST 2.jpg"
    original = changed.stat()
    changed.write_bytes(jpeg(9))
    os.utime(changed, ns=(original.st_atime_ns, original.st_mtime_ns))
    (tree / rows[3]["folder_path"] / "WF-TEST 3.jpg").unlink()
    write_plan(path, rows)
    results = apply(path, administrator, expect_errors=True)
    assert [row["status"] for row in results] == ["rejected"] * 4 + ["imported"]
    assert all("changed or were removed" in row["reason"] for row in results[2:4])
    assert Asset.objects.count() == 1


def test_apply_preflight_and_missing_tags(tree, administrator, editor, monkeypatch, settings):
    put(tree, "WF-TEST مرحلة/نهائي/WF-TEST ملف.jpg", jpeg())
    path, rows, _ = plan(tree, administrator)
    approve(rows[0])
    write_plan(path, rows)
    with pytest.raises(CommandError, match="Administrator"):
        apply(path, editor)
    with monkeypatch.context() as patch:
        patch.setattr(import_plan, "available_space", lambda path: 0)
        with pytest.raises(CommandError, match="Insufficient storage"):
            apply(path, administrator, create_missing_tags=True)
    assert (
        not Project.objects.exists()
        and not ImportJob.objects.exists()
        and not settings.MEDIA_ROOT.exists()
    )
    assert "Missing tag" in apply(path, administrator, expect_errors=True)[0]["reason"]
    assert not Tag.objects.exists() and not Project.objects.exists()
    path.write_bytes(b"\xffbroken,header")
    with pytest.raises(CommandError, match="valid UTF-8"):
        apply(path, administrator, suffix="invalid")
    path.write_text("folder_path,action\n./,import\n", encoding="utf-8-sig")
    with pytest.raises(CommandError, match="schema version"):
        apply(path, administrator, suffix="schema")


def test_explicit_review_and_creation_rules(tree, administrator, settings):
    put(tree, "WF-TEST first/WF-TEST first.jpg", jpeg())
    path, rows, _ = plan(tree, administrator)
    assert apply(path, administrator)[0]["status"] == "skipped"
    row = rows[0]
    row["action"] = "import"
    write_plan(path, rows)
    assert (
        "create_project=true"
        in apply(path, administrator, suffix="creation", expect_errors=True)[0]["reason"]
    )
    assert not Project.objects.exists()
    approve(row, project_type="one_time", occurrence_title="WF-TEST not applicable")
    write_plan(path, rows)
    assert (
        "Clear occurrence fields"
        in apply(path, administrator, suffix="scope", expect_errors=True)[0]["reason"]
    )
    assert not Occurrence.objects.exists()
    row["occurrence_title"] = ""
    write_plan(path, [row, row])
    results = apply(path, administrator, suffix="collision", expect_errors=True)
    assert len(results) == 2 and all("Duplicate" in row["reason"] for row in results)
    assert not Asset.objects.exists() and not Project.objects.exists()
    settings.MEDIA_ROOT = tree / "WF-TEST managed"
    with pytest.raises(CommandError, match="overlaps managed"):
        apply(path, administrator, suffix="overlap")


def test_target_exact_matches_and_conflicts(tree, administrator):
    put(tree, "WF-TEST series/WF-TEST بتاريخ ٢٣-٠٣-٢٠٢٥/WF-TEST ملف.jpg", jpeg())
    path, rows, _ = plan(tree, administrator)
    row = rows[0]
    approve(row)
    project_data = dict(
        name=row["project_name"], project_type=row["project_type"], created_by=administrator
    )
    project = Project.objects.create(**project_data, is_sensitive=True)
    write_plan(path, rows)
    assert "sensitivity" in apply(path, administrator, expect_errors=True)[0]["reason"]
    second = Project.objects.create(**project_data)
    assert (
        "Ambiguous project"
        in apply(path, administrator, suffix="project", expect_errors=True)[0]["reason"]
    )
    second.delete()
    row.update(sensitive="true", create_project="false")
    write_plan(path, rows)
    occurrence_data = dict(project=project, title=row["occurrence_title"], created_by=administrator)
    starts = datetime(2025, 3, 23, 15, tzinfo=ZoneInfo("Africa/Cairo"))
    first = Occurrence.objects.create(**occurrence_data, starts_at=starts)
    duplicate = Occurrence.objects.create(**occurrence_data, starts_at=starts)
    assert (
        "Ambiguous occurrence"
        in apply(path, administrator, suffix="occurrence", expect_errors=True)[0]["reason"]
    )
    duplicate.delete()
    result = apply(path, administrator, suffix="reuse")[0]
    assert result["project_result"] == result["occurrence_result"] == "existing"
    assert result["occurrence_id"] == str(first.pk)


@pytest.mark.django_db(transaction=True)
def test_concurrent_import_target_resolution(administrator):
    row = dict(
        project_name="WF-TEST concurrent",
        project_type="recurring_occasion",
        occurrence_title="WF-TEST event",
        occurrence_date="2025-03-23",
        sensitive="false",
        tags="",
        create_project="true",
    )
    values = import_plan.reviewed_values(row)
    gate = Barrier(2, timeout=10)

    def resolve():
        try:
            gate.wait()
            return import_plan.resolve_target(row, values, administrator)[0].pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = [task.result(timeout=15) for task in (pool.submit(resolve), pool.submit(resolve))]
    assert len(set(ids)) == Project.objects.count() == Occurrence.objects.count() == 1


@pytest.mark.parametrize("operation", ["link", "tags", "provenance", "during_provenance"])
def test_recovery_after_ingestion(tree, administrator, monkeypatch, operation):
    put(tree, "WF-TEST first/WF-TEST asset.jpg", jpeg(9))
    put(tree, "WF-TEST second/WF-TEST asset.jpg", jpeg(10))
    path, rows, _ = plan(tree, administrator)
    for row in rows:
        approve(row, tags="WF-TEST Location")
    write_plan(path, rows)
    link = import_plan.add_asset_links
    persist = import_plan.save_source_path
    tag_add = Asset.tags.related_manager_cls.add

    def patch_link(target, actor, ids):
        if operation == "link" and target.name == "WF-TEST first":
            raise RuntimeError()
        return link(target, actor, ids)

    def patch_tags(manager, *values, **kwargs):
        if manager.instance.original_filename == "WF-TEST asset.jpg" and (
            manager.instance.projects.filter(name="WF-TEST first").exists() and operation == "tags"
        ):
            raise RuntimeError()
        return tag_add(manager, *values, **kwargs)

    def patch_provenance(asset, job, relative):
        if relative.startswith("WF-TEST first/"):
            if operation == "provenance":
                raise RuntimeError()
            if operation == "during_provenance":
                persist(asset, job, relative)
                raise RuntimeError()
        return persist(asset, job, relative)

    with monkeypatch.context() as patch:
        patch.setattr(import_plan, "add_asset_links", patch_link)
        patch.setattr(Asset.tags.related_manager_cls, "add", patch_tags)
        patch.setattr(import_plan, "save_source_path", patch_provenance)
        results = apply(path, administrator, create_missing_tags=True, expect_errors=True)
    assert results[0]["status"] == "partial" and results[0]["retryable"] == "true"
    assert results[0]["reason"].startswith(operation.split("_")[-1])
    assert results[1]["status"] == "imported"
    asset = Asset.objects.get(pk=results[0]["asset_id"])
    assert (
        not asset.projects.exists() and not asset.tags.exists() and not asset.source_paths.exists()
    )
    retry = apply(path, administrator, suffix="recovery")
    assert [row["status"] for row in retry] == ["matched", "already_completed"]
    assert Asset.objects.count() == AssetSourcePath.objects.count() == 2
    assert asset.projects.count() == asset.tags.count() == 1
