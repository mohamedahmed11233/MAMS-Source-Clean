"""Private, owner-scoped orchestration for the reviewable import engine."""

import csv
import hashlib
import json
import logging
import os
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4

from celery import shared_task
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.access import is_administrator, visible_classified
from apps.users.models import User

from . import import_plan as engine
from .importing import safe_source_path
from .models import Asset

logger = logging.getLogger(__name__)
ACTIVE = {"queued", "scanning", "validating", "applying"}
VISIBLE_FIELDS = (
    "id root_alias subpath owner_name created_at updated_at completed_at status operation revision "
    "summary progress confirmation error attempt hashed interrupted create_missing_tags "
    "validated_token"
).split()


def workspace():
    path = Path(settings.FOLDER_IMPORT_WORKSPACE)
    candidate = path.resolve()
    excluded = [
        settings.MEDIA_ROOT,
        settings.STATIC_ROOT,
        *settings.STATICFILES_DIRS,
        *settings.MEDIA_IMPORT_ROOTS.values(),
    ]
    for entry in excluded:
        if entry:
            blocked = Path(entry).resolve()
            if candidate.is_relative_to(blocked) or blocked.is_relative_to(candidate):
                raise ValidationError("مساحة عمل الاستيراد غير مضبوطة.")
    if path.is_symlink() or path.is_junction():
        raise ValidationError("مساحة عمل الاستيراد غير مضبوطة.")
    return candidate


def normalized_id(job_id):
    try:
        return str(UUID(str(job_id)))
    except ValueError as error:
        raise NotFound() from error


def job_dir(job_id):
    path = workspace() / normalized_id(job_id)
    if path.is_symlink() or path.is_junction():
        raise NotFound()
    return path


def artifact(job_id, name):
    # Filenames are constants or generated from an internal integer attempt.
    path = job_dir(job_id) / name
    if path.is_symlink() or path.is_junction():
        raise NotFound()
    return path


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, data):
    temp = path.with_name(f".{uuid4().hex}.tmp")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_job(job_id, actor_id=None):
    try:
        job = load_json(artifact(job_id, "job.json"))
    except FileNotFoundError as error:
        raise NotFound() from error
    if actor_id is not None and job["owner_id"] != actor_id:
        raise NotFound()
    return job


def save_job(job, **values):
    job.update(values, updated_at=timezone.now().isoformat())
    save_json(artifact(job["id"], "job.json"), job)


def public_job(job):
    return {key: job.get(key) for key in VISIBLE_FIELDS}


def history(actor):
    result = []
    if workspace().exists():
        for path in workspace().iterdir():
            try:
                if not path.is_dir():
                    continue
                job = read_job(path.name, actor.pk)
                result.append(public_job(job))
            except NotFound:
                continue
    return sorted(result, key=lambda row: row["created_at"], reverse=True)


def browse(alias, subpath):
    try:
        root, target, managed = engine.open_source(alias, subpath)
        children = []
        for path in target.iterdir():
            relative = path.relative_to(root).as_posix()
            try:
                safe_source_path(root, relative, managed)
                if path.is_dir() and not engine.directory_collides(root, path):
                    children.append({"name": path.name, "path": relative})
            except ValidationError:
                continue
        relative = target.relative_to(root)
        return {
            "root_alias": alias,
            "path": relative.as_posix(),
            "parent": relative.parent.as_posix() if relative.parts else None,
            "directories": sorted(children, key=lambda entry: entry["name"].casefold()),
        }
    except (CommandError, OSError, ValueError) as error:
        raise ValidationError("المجلد غير متاح داخل مصادر الاستيراد المعتمدة.") from error


def create_scan(actor, data):
    # Resolve immediately to reject unsafe requests before creating any artifact.
    root, target, _ = engine.open_source(data["root_alias"], data["subpath"])
    engine.mapping_rules(data["mapping"])
    job_id = str(uuid4())
    job_dir(job_id).mkdir(mode=0o700, parents=True)
    job = {
        "id": job_id,
        "root_alias": data["root_alias"],
        "subpath": target.relative_to(root).as_posix(),
        "owner_id": actor.pk,
        "owner_name": actor.username,
        "created_at": timezone.now().isoformat(),
        "revision": 0,
        "attempt": 0,
        "mapping": data["mapping"],
        "hashed": data["hashed"],
    }
    queue(job, "scan")
    return job


def queue(job, operation):
    save_job(
        job,
        status="queued",
        operation=operation,
        token=uuid4().hex,
        error="",
        interrupted=False,
    )


def dispatch(job):
    try:
        run_folder_import.apply_async(args=[job["id"], job["token"]], retry=False)
    except Exception:
        with transaction.atomic():
            engine.lock_identity("folder-import-state", job["id"])
            latest = read_job(job["id"])
            if latest["token"] == job["token"] and latest["status"] == "queued":
                save_job(latest, status="queue_failed", error="تعذر الاتصال بطابور المهام.")


def review_rows(job):
    try:
        return load_json(artifact(job["id"], "review.json"))
    except FileNotFoundError as error:
        raise ValidationError("انتظر اكتمال مسح المجلدات.") from error


def update_review(job, edits):
    rows = review_rows(job)
    seen = set()
    for edit in edits:
        index = edit["index"]
        if index >= len(rows) or index in seen:
            raise ValidationError("صف المراجعة غير صالح.")
        seen.add(index)
        row = rows[index]
        if edit["changes"].get("action") == "import" and not int(row["supported_count"]):
            raise ValidationError("هذا المجلد لا يحتوي على ملفات صالحة للاستيراد.")
        row.update(edit["changes"])
    save_json(artifact(job["id"], "review.json"), rows)
    save_job(job, revision=job["revision"] + 1, status="review", confirmation=None, error="")


def write_review(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        export_csv(stream, rows, engine.PLAN_FIELDS)


def export_csv(stream, rows, fields):
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        engine.write_row(writer, {key: row.get(key, "") for key in fields})


def results_path(job, attempt):
    return artifact(job["id"], f"results-{attempt}.csv")


def result_rows(job, attempt):
    if not 1 <= attempt <= job["attempt"]:
        return []
    try:
        with results_path(job, attempt).open(encoding="utf-8-sig", newline="") as stream:
            # A worker may still be writing the final line of the current result stream.
            return [
                {key: engine.read_value(value) for key, value in row.items()}
                for row in csv.DictReader(stream)
                if None not in row and None not in row.values()
            ]
    except FileNotFoundError:
        return []


def latest_results(job):
    latest = {}
    for attempt in range(1, job["attempt"] + 1):
        for row in result_rows(job, attempt):
            latest[row["folder_path"], row["relative_path"]] = row
    return list(latest.values())


def with_processing(job, rows, actor):
    if not rows:
        return rows
    mapped = {
        row["folder_path"]: (row["project_name"], row["occurrence_title"])
        for row in review_rows(job)
    }
    ids = {int(row["asset_id"]) for row in rows if row["asset_id"].isdigit()}
    states = dict(
        visible_classified(Asset.objects.filter(pk__in=ids), actor).values_list(
            "pk",
            "processing_status",
        )
    )
    output = []
    for row in rows:
        name, occurrence = mapped.get(row["folder_path"], ("", ""))
        item = {**row, "project_name": name, "occurrence_title": occurrence}
        if row["asset_id"].isdigit():
            key = int(row["asset_id"])
            item["asset_id"] = row["asset_id"] if key in states else ""
            item["processing_status"] = states.get(key, "")
        output.append(item)
    return output


def csv_export(rows, fields):
    output = StringIO(newline="")
    export_csv(output, rows, fields)
    return output.getvalue().encode("utf-8-sig")


def confirmation(checked, bytes_needed, free_bytes, actor, create_tags):
    projects, occurrences = {}, {}
    missing_tags, tags, duplicate_keys = set(), set(), set()
    supported = rejected = sensitive = directories = duplicates = 0
    warnings = []
    estimated = False
    for entry in checked:
        if isinstance(entry, dict):
            if entry["status"] == "rejected":
                raise CommandError(f"{entry['folder_path']}: {entry['reason']}")
            continue
        row, values, items = entry
        name, kind, title, day, restricted, reviewed_tags = values
        ready = [item for item in items if not item.error]
        if not ready:
            rejected += len(items)
            continue
        _, details = engine.resolve_target(row, values, actor, preview=True)
        engine.resolve_tags(reviewed_tags, create_tags, missing=missing_tags)
        key = (name, kind)
        if key in projects and projects[key]["sensitive"] != restricted:
            raise CommandError(f"{name}: الصفوف تستخدم إعدادات حساسية مختلفة للمشروع.")
        projects[key] = {
            "name": name,
            "type": kind,
            "sensitive": restricted,
            "new": details["project_result"] == "created",
        }
        if title:
            occurrences[(*key, title, day)] = {
                "project": name,
                "title": title,
                "date": day.isoformat(),
                "new": details["occurrence_result"] == "created",
            }
        directories += 1
        supported += len(ready)
        rejected += len(items) - len(ready)
        sensitive += len(ready) if restricted else 0
        if row["review_reason"]:
            warnings.append({"folder": row["folder_path"], "reason": row["review_reason"]})
        tags.update(reviewed_tags)
        if row["hashed"] == "true":
            estimated = True
            duplicates += engine.duplicate_count(ready, actor, restricted, duplicate_keys)
    if not supported:
        raise CommandError("اختر صفًا صالحًا واحدًا على الأقل للاستيراد.")
    return {
        "directories": directories,
        "supported": supported,
        "rejected": rejected,
        "sensitive": sensitive,
        "copy_bytes": bytes_needed,
        "free_bytes": free_bytes,
        "projects": list(projects.values()),
        "occurrences": list(occurrences.values()),
        "tags": sorted(tags),
        "new_tags": sorted(missing_tags),
        "warnings": warnings,
        "expected_duplicates": duplicates if estimated else None,
    }


def execution_lock_key(job_id):
    digest = hashlib.sha256(f"folder-import-worker:{job_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@contextmanager
def execution_lock(job_id):
    key = execution_lock_key(job_id)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        acquired = cursor.fetchone()[0]
    try:
        yield acquired
    finally:
        if acquired:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [key])


def detect_interruption(job):
    if job["status"] not in ACTIVE - {"queued"}:
        return job
    with execution_lock(job["id"]) as acquired:
        if acquired:
            with transaction.atomic():
                engine.lock_identity("folder-import-state", job["id"])
                job = read_job(job["id"])
                if job["status"] in ACTIVE - {"queued"}:
                    save_job(
                        job,
                        status="failed",
                        interrupted=True,
                        completed_at=timezone.now().isoformat(),
                        error="توقف عامل الاستيراد قبل اكتمال المهمة.",
                    )
    return job


def run_scan(job, actor):
    output = artifact(job["id"], f"scan-{job['token']}.csv")
    summary = engine.generate_plan(
        alias=job["root_alias"],
        subpath=job["subpath"],
        output=output,
        actor=actor,
        rules=engine.mapping_rules(job["mapping"]),
        hashed=job["hashed"],
        progress=lambda counters: save_job(job, progress=counters),
    )
    rows = engine.read_plan(output, job["root_alias"])
    summary["expected_duplicates"] = (
        sum(int(row["expected_duplicates"] or 0) for row in rows) if job["hashed"] else None
    )
    save_json(artifact(job["id"], "review.json"), rows)
    save_job(job, status="review", summary=summary, revision=1, progress=None)


def run_validation(job, actor):
    staged = artifact(job["id"], f"validated-{job['token']}.csv")
    write_review(staged, review_rows(job))
    _, _, checked, needed, free = engine.prepare_reviewed_plan(alias=job["root_alias"], plan=staged)
    preview = confirmation(checked, needed, free, actor, job["create_missing_tags"])
    save_job(job, status="validated", confirmation=preview, validated_token=job["token"])


def run_apply(job, actor):
    staged = artifact(job["id"], f"validated-{job['validated_token']}.csv")
    only = (
        {folder: set(files) for folder, files in job["retry_files"].items()}
        if job.get("retry_files") is not None
        else None
    )
    save_job(job, progress={"stage": "preflight"})
    totals = engine.apply_reviewed_plan(
        alias=job["root_alias"],
        plan=staged,
        output=results_path(job, job["attempt"]),
        actor=actor,
        create_missing_tags=job["create_missing_tags"],
        strict=True,
        only_files=only,
        subpath=job["subpath"],
        progress=lambda stage, counters: save_job(job, progress={**counters, "stage": stage}),
        validate=lambda checked, needed, free: confirmation(
            checked,
            needed,
            free,
            actor,
            job["create_missing_tags"],
        ),
    )
    results = latest_results(job)
    if job["attempt"] > 1:
        for key in (
            "imported",
            "matched",
            "already_completed",
            "partial",
            "failed",
            "rejected",
            "skipped",
        ):
            totals[key] = sum(row["status"] == key for row in results)
        totals["processed_directories"] = len(
            {row["folder_path"] for row in results if row["relative_path"]}
        )
    status = (
        "complete_with_issues"
        if totals["failed"] or totals["partial"] or totals["rejected"]
        else "complete"
    )
    save_job(job, status=status, progress=totals, completed_at=timezone.now().isoformat())


@shared_task(soft_time_limit=14300, time_limit=14400)
def run_folder_import(job_id, token):
    with execution_lock(job_id) as acquired:
        if not acquired:
            return
        with transaction.atomic():
            engine.lock_identity("folder-import-state", job_id)
            job = read_job(job_id)
            if job["token"] != token or job["status"] != "queued":
                return
            operation = job["operation"]
            save_job(
                job,
                status={"scan": "scanning", "validate": "validating", "apply": "applying"}[
                    operation
                ],
            )
        try:
            actor = User.objects.filter(pk=job["owner_id"], is_active=True).first()
            if actor is None or not is_administrator(actor):
                raise CommandError("حساب مدير النظام غير نشط أو لم يعد مخولًا.")
            {"scan": run_scan, "validate": run_validation, "apply": run_apply}[operation](
                job, actor
            )
        except (CommandError, ValueError) as error:
            save_job(
                job, status="failed", error=str(error), completed_at=timezone.now().isoformat()
            )
        except Exception:
            logger.exception("Folder import job %s failed", job_id)
            save_job(
                job,
                status="failed",
                error="تعذر إكمال عملية الاستيراد.",
                interrupted=operation == "apply",
                completed_at=timezone.now().isoformat(),
            )
