import csv
import hashlib
import json
import os
import re
import shutil
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError as ModelValidationError
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import Func
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.core.access import can_access, is_administrator, visible_classified
from apps.projects.asset_links import add_asset_links, lock_link_target
from apps.projects.models import Occurrence, Project
from apps.users.models import User

from .importing import import_directory, outside_import_tree, safe_source_path
from .ingestion import ingest_path
from .media import metadata, validate_media
from .models import Asset, AssetSourcePath, ImportJob, Tag
from .storage import checksum

PLAN_FIELDS = (
    "schema_version root_alias folder_path original_filenames action create_project project_name "
    "project_type occurrence_title occurrence_date date_source needs_review review_reason tags "
    "sensitive file_count bytes supported_count rejected_count rejected_reasons "
    "expected_duplicates notes inventory_sha256 hashed"
).split()
RESULT_FIELDS = (
    "folder_path relative_path original_filename project_result project_id occurrence_result "
    "occurrence_id asset_id asset_result link_status tag_status provenance_status "
    "processing_status status reason retryable"
).split()
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
DATE_PATTERN = re.compile(r"(?<!\d)(\d{1,4})([-/.])(\d{1,2})\2(\d{1,4})(?!\d)")
SHA256 = re.compile(r"[0-9a-f]{64}")
RULE_FIELDS = {"pattern", "project_name", "project_type", "occurrence_title", "tags", "sensitive"}
ROWS = {"import", "skip", "review", "reject"}
FILE_ERRORS = (OSError, ValueError, APIException, ModelValidationError)


def actor_for(username):
    actor = User.objects.filter(username=username, is_active=True).first()
    if actor is None or not is_administrator(actor):
        raise CommandError("An active Administrator account is required.")
    return actor


def open_source(alias, subpath=""):
    managed = Path(settings.MEDIA_ROOT).resolve()
    if len(alias) > 100 or not re.fullmatch(r"[\w .-]+", alias):
        raise CommandError("Use a valid configured import root alias.")
    try:
        root, _ = import_directory(alias)
        target = safe_source_path(root, subpath, managed)
        _, target = import_directory(alias, target.relative_to(root).as_posix())
    except (APIException, OSError, ValueError) as error:
        raise CommandError("The approved source directory is invalid or unavailable.") from error
    if root.is_relative_to(managed) or managed.is_relative_to(root):
        raise CommandError("The selected source overlaps managed media storage.")
    return root, target, managed


def csv_path(value, root, managed):
    path = Path(value)
    if path.is_symlink() or path.is_junction():
        raise CommandError("Use a regular CSV path without a symlink or junction.")
    path = path.resolve()
    if not outside_import_tree(path, root, managed) or not path.parent.is_dir():
        raise CommandError("Use an existing CSV directory outside the source and managed storage.")
    return path


def available_space(managed):
    if settings.MEDIA_REQUIRE_EXISTING_ROOT and not managed.is_dir():
        raise CommandError("The managed media destination must exist.")
    if settings.MEDIA_STORAGE_SENTINEL:
        marker = (managed / settings.MEDIA_STORAGE_SENTINEL).resolve()
        if not marker.is_relative_to(managed) or not marker.is_file():
            raise CommandError("The managed media storage marker is unavailable.")
    ancestor = next((path for path in (managed, *managed.parents) if path.is_dir()), None)
    if ancestor is None:
        raise CommandError("The managed media volume is unavailable.")
    return shutil.disk_usage(ancestor).free


def identifier(value):
    return unicodedata.normalize("NFC", value)


def collision_key(value):
    return identifier(value).casefold().rstrip(" .")


def excel_value(value):
    if isinstance(value, str) and (
        value.startswith("'") or value.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


def read_value(value):
    if value.startswith("'") and excel_value(value[1:]) == value:
        return value[1:]
    return value


def write_row(writer, row):
    writer.writerow({key: excel_value(value) for key, value in row.items()})


def text_preview(values):
    items = list(values)
    while True:
        result = json.dumps(items, ensure_ascii=False)
        if len(result) <= 15000:
            return result
        items = items[: len(items) // 2]
        items.append("… see source folder for remaining entries")


def folder_date(name):
    matches = list(DATE_PATTERN.finditer(name.translate(DIGITS)))
    if not matches:
        return None, "No date in folder name"
    if len(matches) != 1:
        return None, "Multiple dates in folder name"
    first, _, middle, last = matches[0].groups()
    try:
        if len(first) == 4 and len(last) <= 2:
            return date(int(first), int(middle), int(last)), ""
        if len(last) == 4 and len(first) <= 2:
            found = date(int(last), int(middle), int(first))
            return found, "Ambiguous numeric date proposed day-first" if int(first) <= 12 else ""
    except ValueError:
        pass
    return None, "Invalid date in folder name"


def read_mapping(path):
    if not path:
        return []
    try:
        return mapping_rules(json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except (ValueError, OSError) as error:
        raise CommandError("Invalid mapping JSON, rule, or regular expression.") from error


def mapping_rules(data):
    try:
        rules = data["rules"]
        if set(data) != {"rules"} or not isinstance(rules, list):
            raise ValueError()
        result = []
        for rule in rules:
            if not isinstance(rule, dict) or set(rule) - RULE_FIELDS:
                raise ValueError()
            for field in ("project_name", "project_type", "occurrence_title"):
                if field in rule and not isinstance(rule[field], str):
                    raise ValueError()
            if "project_type" in rule and rule["project_type"] not in Project.Type.values:
                raise ValueError()
            if "sensitive" in rule and type(rule["sensitive"]) is not bool:
                raise ValueError()
            if "tags" in rule and (
                not isinstance(rule["tags"], list)
                or not all(isinstance(tag, str) and ";" not in tag for tag in rule["tags"])
            ):
                raise ValueError()
            pattern = re.compile(rule["pattern"])
            result.append((pattern, rule))
        return result
    except (KeyError, TypeError, ValueError, OSError, re.error) as error:
        raise CommandError("Invalid mapping JSON, rule, or regular expression.") from error


def final_folder(path):
    return path.name.casefold() in {"نهائي", "final"}


def proposal(folder, root, rules):
    relative = folder.relative_to(root).as_posix()
    effective = folder.parent if folder != root and final_folder(folder) else folder
    nested = effective != root and effective.parent != root
    title = effective.name
    found, warning = folder_date(title)
    tags = []
    location = re.search(r"(?:العلامة|علامة)(?:\s+الدولية)?\s*(\d+)", title.translate(DIGITS))
    if location is None and re.fullmatch(r"\d+", title.translate(DIGITS)) and nested:
        location = re.fullmatch(r"(\d+)", title.translate(DIGITS))
    if location:
        tags.append(f"علامة {location[1]}")
    values = {
        "project_name": effective.parent.name if nested else title,
        "project_type": "recurring_occasion" if found or nested else "ongoing",
        "occurrence_title": title,
        "sensitive": False,
    }
    for pattern, rule in rules:
        if match := pattern.search(identifier(relative)):
            try:
                for key in ("project_name", "project_type", "occurrence_title", "sensitive"):
                    if key in rule:
                        values[key] = match.expand(rule[key]) if key != "sensitive" else rule[key]
                tags.extend(match.expand(tag) for tag in rule.get("tags", []))
            except (IndexError, re.error) as error:
                raise CommandError("A mapping rule references an invalid capture group.") from error
    if final_folder(folder):
        tags.append("نهائي")
    if values["project_type"] != Project.Type.RECURRING:
        values["occurrence_title"] = ""
        found = None
    return values, found, warning, list(dict.fromkeys(tags))


@dataclass
class SourceFile:
    path: Path
    size: int = 0
    mtime: int = 0
    digest: str = ""
    captured: date | None = None
    error: str = ""


def failure_reason(error):
    if isinstance(error, APIException):
        return str(error.detail)
    if isinstance(error, ModelValidationError):
        return " ".join(error.messages)
    if isinstance(error, ValueError):
        return str(error)
    return f"{type(error).__name__}: operation could not be completed."


def inspect_file(path, root, managed, *, hashed):
    item = SourceFile(path)
    try:
        safe_source_path(root, path.relative_to(root).as_posix(), managed)
        if not path.is_file():
            raise ValueError("Source file is unavailable or is not a regular file.")
        stat = path.stat()
        item.size, item.mtime = stat.st_size, stat.st_mtime_ns
        if len(path.name) > Asset._meta.get_field("original_filename").max_length:
            raise ValueError("Filename exceeds the asset limit.")
        if item.size > settings.MEDIA_MAX_FILE_BYTES:
            raise ValueError("File exceeds the configured upload limit.")
        kind = validate_media(path, path.name)
        captured = metadata(path, kind)["capture_date"]
        if captured:
            item.captured = captured.astimezone(ZoneInfo(settings.TIME_ZONE)).date()
        if hashed:
            item.digest = checksum(path)[0]
        current = path.stat()
        if (current.st_size, current.st_mtime_ns) != (item.size, item.mtime):
            raise ValueError("Source changed while reading.")
    except FILE_ERRORS as error:
        item.error = failure_reason(error)
    return item


def folder_inventory(folder, filenames, root, managed, hashed):
    names = {}
    for path in folder.iterdir():
        names.setdefault(collision_key(path.name), []).append(path.name)
    file_items = []
    for name in sorted(filenames):
        item = inspect_file(folder / name, root, managed, hashed=hashed)
        if len(names[collision_key(name)]) > 1:
            item.error = "Unicode or case-insensitive name collision."
        file_items.append(item)
    return file_items


def inventory_digest(folder, items, root):
    fingerprint = [[item.path.name, item.size, item.mtime, item.digest] for item in items]
    identity = [folder.relative_to(root).as_posix(), fingerprint]
    return hashlib.sha256(json.dumps(identity, ensure_ascii=True).encode("utf-8")).hexdigest()


def directory_collides(root, folder):
    while folder != root:
        key = collision_key(folder.name)
        if sum(collision_key(path.name) == key for path in folder.parent.iterdir()) > 1:
            return True
        folder = folder.parent
    return False


def walk_sources(root, target, managed):
    def walk_error(error):
        raise CommandError("A source directory could not be listed.") from error

    scanned = 0
    for folder, directories, filenames in os.walk(target, followlinks=False, onerror=walk_error):
        folder = Path(folder)
        # Use the same containment rules for discovered directories and reviewed CSV paths.
        for name in sorted(directories):
            child = folder / name
            try:
                safe_source_path(root, child.relative_to(root).as_posix(), managed)
            except APIException:
                directories.remove(name)
                filenames.append(name)
        directories.sort()
        scanned += len(filenames)
        if scanned > settings.MEDIA_IMPORT_MAX_FILES:
            raise CommandError("The source exceeds the configured import file limit.")
        if filenames:
            yield folder, filenames


def duplicate_count(items, actor, sensitive, checked):
    known = visible_classified(Asset.objects.all(), actor).filter(is_sensitive=sensitive)
    count = 0
    for item in items:
        if item.error:
            continue
        key = (sensitive, item.digest, item.size)
        if (
            key in checked
            or known.filter(checksum=item.digest, size_bytes=item.size)
            .exclude(storage_key="")
            .exists()
        ):
            count += 1
        checked.add(key)
    return count


def generate_plan(*, alias, subpath, output, actor, rules, hashed, progress=None):
    root, target, managed = open_source(alias, subpath)
    destination = csv_path(output, root, managed)
    totals = dict(rows=0, supported=0, rejected=0, source_bytes=0, copy_bytes=0, review=0)
    free_bytes = available_space(managed)
    checked = set()
    with destination.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, PLAN_FIELDS)
        writer.writeheader()
        for folder, names in walk_sources(root, target, managed):
            values, found, warning, tags = proposal(folder, root, rules)
            items = folder_inventory(folder, names, root, managed, hashed)
            if directory_collides(root, folder):
                for item in items:
                    item.error = "Unicode or case-insensitive directory collision."
            supported = [item for item in items if not item.error]
            rejected = [item for item in items if item.error]
            dates = sorted({item.captured for item in supported if item.captured})
            reason = [warning] if warning else []
            if found is None and dates:
                reason.append(f"Capture range {dates[0]} to {dates[-1]}")
            if len(dates) > 1:
                reason.append(f"Folder mixes multiple capture days ({dates[0]} to {dates[-1]})")
            missing = sum(item.captured is None for item in supported)
            if missing:
                reason.append(f"{missing} supported file(s) without capture metadata")
            if rejected:
                reason.append(f"{len(rejected)} rejected file(s)")
            source_bytes = sum(item.size for item in items)
            source = "folder_name" if found else "capture_range" if dates else "none"
            write_row(
                writer,
                {
                    **values,
                    "schema_version": "1",
                    "root_alias": alias,
                    "folder_path": folder.relative_to(root).as_posix(),
                    "original_filenames": text_preview(item.path.name for item in items),
                    "action": "review" if supported else "reject",
                    "create_project": "false",
                    "occurrence_date": found or "",
                    "date_source": source,
                    "needs_review": str(bool(reason)).lower(),
                    "review_reason": "; ".join(reason),
                    "tags": ";".join(tags),
                    "sensitive": str(values["sensitive"]).lower(),
                    "file_count": len(items),
                    "bytes": source_bytes,
                    "supported_count": len(supported),
                    "rejected_count": len(rejected),
                    "rejected_reasons": text_preview(
                        [item.path.name, item.error] for item in rejected
                    ),
                    "expected_duplicates": duplicate_count(
                        items, actor, values["sensitive"], checked
                    )
                    if hashed
                    else "",
                    "inventory_sha256": inventory_digest(folder, items, root),
                    "hashed": str(hashed).lower(),
                },
            )
            totals["rows"] += 1
            totals["review"] += bool(supported)
            totals["supported"] += len(supported)
            totals["rejected"] += len(rejected)
            totals["source_bytes"] += source_bytes
            totals["copy_bytes"] += sum(item.size for item in supported)
            if progress:
                progress({**totals, "free_bytes": free_bytes})
    return {**totals, "free_bytes": free_bytes}


def boolean(value):
    if value not in ("true", "false"):
        raise ValueError("Use true or false for Boolean values.")
    return value == "true"


def read_plan(path, alias):
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            fields = reader.fieldnames or []
            if len(fields) != len(PLAN_FIELDS) or set(fields) != set(PLAN_FIELDS):
                raise CommandError("The plan CSV columns do not match schema version 1.")
            rows = []
            for row in reader:
                if None in row or None in row.values():
                    raise CommandError(f"Malformed CSV record at line {reader.line_num}.")
                row = {key: read_value(value) for key, value in row.items()}
                if any(
                    any(ord(character) < 32 and character not in "\r\n\t" for character in value)
                    for value in row.values()
                ):
                    raise CommandError(f"Invalid control character at line {reader.line_num}.")
                if row["schema_version"] != "1" or row["root_alias"] != alias:
                    raise CommandError(
                        f"Schema version or root alias mismatch at line {reader.line_num}."
                    )
                rows.append(row)
                if len(rows) > settings.MEDIA_IMPORT_MAX_FILES:
                    raise CommandError("The plan exceeds the configured import file limit.")
            return rows
    except (OSError, UnicodeError, csv.Error) as error:
        raise CommandError("Cannot read the plan as a valid UTF-8 CSV.") from error


def reviewed_values(row):
    project_name = identifier(row["project_name"].strip())
    project_type = row["project_type"]
    title = identifier(row["occurrence_title"].strip())
    day = row["occurrence_date"]
    if not project_name or len(project_name) > 200 or project_type not in Project.Type.values:
        raise ValueError("Provide a valid project name and type.")
    if project_type == Project.Type.RECURRING:
        if not title or len(title) > 200 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise ValueError("Recurring projects require an occurrence title and YYYY-MM-DD date.")
        day = date.fromisoformat(day)
    elif title or day:
        raise ValueError("Clear occurrence fields for ongoing and one-time projects.")
    tags = list(
        dict.fromkeys(identifier(tag.strip()) for tag in row["tags"].split(";") if tag.strip())
    )
    if any(len(tag) > 100 or "\n" in tag or "\r" in tag for tag in tags):
        raise ValueError("Invalid tag name.")
    return project_name, project_type, title, day, boolean(row["sensitive"]), tags


def named(queryset, field, value):
    return queryset.alias(import_name=Func(field, function="NORMALIZE")).filter(import_name=value)


def lock_identity(*values):
    content = json.dumps(values, ensure_ascii=True).encode()
    key = int.from_bytes(hashlib.sha256(content).digest()[:8], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def exact_record(queryset, label):
    records = list(queryset[:2])
    if len(records) > 1:
        raise ValueError(f"Ambiguous {label} match.")
    if records and records[0].deleted_at is not None:
        raise ValueError(f"Matching {label} is in the recycle bin.")
    return records[0] if records else None


@transaction.atomic
def resolve_target(row, values, actor, *, preview=False):
    name, kind, title, day, sensitive, _ = values
    projects = Project.all_objects.filter(project_type=kind)
    if not preview:
        lock_identity("import.project", name, kind)
        projects = projects.select_for_update()
    project = exact_record(named(projects, "name", name), "project")
    project_result = "existing"
    if project is None:
        if not boolean(row["create_project"]):
            raise ValueError("Missing project. Set create_project=true to permit creation.")
        project = Project(name=name, project_type=kind, is_sensitive=sensitive, created_by=actor)
        if not preview:
            project.save()
        project_result = "created"
    if (project.pk and not can_access(project, actor, "edit")) or project.is_sensitive != sensitive:
        raise ValueError("Project sensitivity or edit permission does not match the reviewed plan.")
    details = {"project_result": project_result, "project_id": project.pk}
    if kind != Project.Type.RECURRING:
        return project, {**details, "occurrence_result": "not_applicable"}
    zone = ZoneInfo(settings.TIME_ZONE)
    starts_at = datetime.combine(day, time.min, tzinfo=zone)
    next_day = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
    if preview and not project.pk:
        return None, {**details, "occurrence_result": "created"}
    occurrences = Occurrence.all_objects.filter(
        project=project, starts_at__gte=starts_at, starts_at__lt=next_day
    )
    if not preview:
        occurrences = occurrences.select_for_update()
    occurrence = exact_record(named(occurrences, "title", title), "occurrence")
    occurrence_result = "existing"
    if occurrence is None:
        if preview:
            return None, {**details, "occurrence_result": "created"}
        occurrence = Occurrence.objects.create(
            project=project, title=title, starts_at=starts_at, created_by=actor
        )
        occurrence_result = "created"
    if not can_access(occurrence, actor, "edit"):
        raise ValueError("The reviewed occurrence cannot be edited.")
    return occurrence, {
        **details,
        "occurrence_result": occurrence_result,
        "occurrence_id": occurrence.pk,
    }


def resolve_tags(names, create_missing, *, missing=None):
    tags = []
    for name in sorted(set(names), key=str.casefold):
        tag = Tag.objects.filter(name__iexact=name).first()
        if tag is None:
            if not create_missing:
                raise ValueError(
                    f"Missing tag: {name}. Create the tag or use --create-missing-tags."
                )
            if missing is not None:
                if Tag.all_objects.filter(name__iexact=name).exists():
                    raise ValueError(f"Tag is in the recycle bin: {name}.")
                missing.add(name)
                continue
            with transaction.atomic():
                lock_identity("import.tag", name.casefold())
                tag = Tag.objects.filter(name__iexact=name).first()
                if tag is None:
                    if Tag.all_objects.filter(name__iexact=name).exists():
                        raise ValueError(f"Tag is in the recycle bin: {name}.")
                    tag = Tag.objects.create(name=name)
        tags.append(tag.pk)
    return sorted(set(tags))


def save_source_path(asset, job, relative):
    return AssetSourcePath.objects.get_or_create(
        asset=asset,
        root_alias=job.root_alias,
        path_sha256=hashlib.sha256(relative.encode("utf-8")).hexdigest(),
        defaults={"relative_path": relative, "import_job": job},
    )


def stage_relationships(target, actor, asset, tag_ids, job, relative, result):
    operation = "link"
    try:
        with transaction.atomic():
            target = lock_link_target(target, actor)
            project = target.project if isinstance(target, Occurrence) else target
            if project.is_sensitive != asset.is_sensitive:
                raise ValueError("The project sensitivity changed after review.")
            already_linked = target.assets.filter(pk=asset.pk).exists()
            (linked,) = add_asset_links(target, actor, [asset.pk])
            # The additive service locks both target and asset for this entire stage.
            operation = "tags"
            if Tag.objects.filter(pk__in=tag_ids).count() != len(tag_ids):
                raise ValueError("A reviewed tag is no longer available.")
            had_tags = set(linked.tags.filter(pk__in=tag_ids).values_list("pk", flat=True))
            linked.tags.add(*tag_ids)
            operation = "provenance"
            _, source_created = save_source_path(linked, job, relative)
            operation = "job tracking"
            job.assets.add(linked)
    except Exception as error:
        result.update(
            status="partial",
            reason=f"{operation}: {failure_reason(error)}",
            retryable="true",
            link_status="rolled_back",
            tag_status="rolled_back",
            provenance_status="rolled_back",
        )
        return
    result.update(
        link_status="linked",
        tag_status="applied" if tag_ids else "not_requested",
        provenance_status="recorded" if source_created else "existing",
        status="matched" if result["asset_result"] == "matched" else "imported",
    )
    if (
        result["asset_result"] == "matched"
        and already_linked
        and (not source_created and set(tag_ids) == had_tags)
    ):
        result["status"] = "already_completed"


def result_for(row, root, item=None, **fields):
    return {
        "folder_path": row["folder_path"],
        "relative_path": item.path.relative_to(root).as_posix() if item else "",
        "original_filename": item.path.name if item else "",
        "link_status": "not_started",
        "tag_status": "not_started",
        "provenance_status": "not_started",
        "retryable": "false",
        **fields,
    }


def checked_rows(rows, root, managed, limit):
    selected = 0
    scanned = 0

    def folder_key(value):
        return tuple(collision_key(part) for part in value.replace("\\", "/").split("/"))

    paths = Counter(folder_key(row["folder_path"]) for row in rows if row["action"] == "import")
    for row in rows:
        action = row["action"]
        if action not in ROWS:
            yield result_for(row, root, status="rejected", reason="Invalid action.")
            continue
        if action != "import" or (limit is not None and selected >= limit):
            yield result_for(row, root, status="skipped", reason=f"Action {action} or row limit.")
            continue
        selected += 1
        try:
            values = reviewed_values(row)
            boolean(row["create_project"])
            hashed = boolean(row["hashed"])
            if not SHA256.fullmatch(row["inventory_sha256"]):
                raise ValueError("Missing or invalid source inventory digest.")
            folder = safe_source_path(root, row["folder_path"], managed)
            if not folder.is_dir():
                raise ValueError("Folder is unavailable or overlaps managed storage.")
            if paths[folder_key(row["folder_path"])] > 1 or directory_collides(root, folder):
                raise ValueError("Duplicate or colliding folder path in the plan.")
            entries = [
                path.name
                for path in folder.iterdir()
                if path.is_symlink() or path.is_junction() or not path.is_dir()
            ]
            scanned += len(entries)
            if scanned > settings.MEDIA_IMPORT_MAX_FILES:
                raise CommandError("Reviewed folders exceed the configured import file limit.")
            items = folder_inventory(folder, entries, root, managed, hashed)
            if inventory_digest(folder, items, root) != row["inventory_sha256"]:
                raise ValueError(
                    "Source files changed or were removed. Generate a new plan for this folder."
                )
            if final_folder(folder) and "نهائي" not in values[-1]:
                values[-1].append("نهائي")
        except FILE_ERRORS as error:
            yield result_for(row, root, status="rejected", reason=failure_reason(error))
        else:
            yield row, values, items


def import_file(row, item, *, root, managed, target, details, actor, job, tag_ids, progress=None):
    result = result_for(row, root, item, **details)
    try:
        actor = actor_for(actor.username)
        path = safe_source_path(root, result["relative_path"], managed)
        stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns) != (item.size, item.mtime) or (
            item.digest and checksum(path)[0] != item.digest
        ):
            return {
                **result,
                "status": "rejected",
                "reason": "Source file changed after preflight. Generate a new plan.",
            }
        asset, matched = ingest_path(
            path=path,
            filename=item.path.name,
            actor=actor,
            options={"is_sensitive": boolean(row["sensitive"]), "notes": row["notes"]},
        )
    except Exception as error:
        result.update(
            status="failed", reason=f"ingestion: {failure_reason(error)}", retryable="true"
        )
        return result
    result.update(
        asset_id=asset.pk,
        asset_result="matched" if matched else "new",
        processing_status=asset.processing_status,
    )
    if progress:
        progress("relationships")
    stage_relationships(target, actor, asset, tag_ids, job, result["relative_path"], result)
    return result


def prepare_reviewed_plan(*, alias, plan, limit=None, only_files=None):
    root, _, managed = open_source(alias)
    plan_path = csv_path(plan, root, managed)
    rows = [
        row
        for row in read_plan(plan_path, alias)
        if only_files is None or row["folder_path"] in only_files
    ]
    checked = list(checked_rows(rows, root, managed, limit))
    if only_files is not None:
        checked = [
            (
                entry[0],
                entry[1],
                [
                    item
                    for item in entry[2]
                    if item.path.relative_to(root).as_posix() in only_files[entry[0]["folder_path"]]
                ],
            )
            if isinstance(entry, tuple)
            else entry
            for entry in checked
        ]
    bytes_needed = sum(
        item.size
        for entry in checked
        if isinstance(entry, tuple)
        for item in entry[2]
        if not item.error
    )
    free = available_space(managed)
    if bytes_needed > free:
        raise CommandError(
            f"مساحة التخزين غير كافية / Insufficient storage: {bytes_needed} bytes needed, "
            f"{free} bytes available."
        )
    return root, managed, checked, bytes_needed, free


def apply_reviewed_plan(
    *,
    alias,
    plan,
    output,
    actor,
    limit=None,
    create_missing_tags=False,
    only_files=None,
    strict=False,
    progress=None,
    subpath="",
    validate=None,
):
    root, managed, checked, bytes_needed, free = prepare_reviewed_plan(
        alias=alias, plan=plan, limit=limit, only_files=only_files
    )
    destination = csv_path(output, root, managed)
    if strict:
        for entry in checked:
            if isinstance(entry, dict) and entry["status"] == "rejected":
                raise CommandError(f"{entry['folder_path']}: {entry['reason']}")
    if validate:
        validate(checked, bytes_needed, free)
    totals = {
        status: 0
        for status in (
            "imported",
            "matched",
            "already_completed",
            "partial",
            "failed",
            "rejected",
            "skipped",
        )
    }
    job = None
    with destination.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, RESULT_FIELDS)
        writer.writeheader()
        directories = 0

        def notify(stage):
            if progress:
                progress(stage, {**totals, "processed_directories": directories})

        def record(result):
            write_row(writer, result)
            stream.flush()
            totals[result["status"]] += 1
            notify("file_recorded")

        completed = False
        try:
            notify("resolving_targets")
            for entry in checked:
                if isinstance(entry, dict):
                    record(entry)
                    continue
                row, values, items = entry
                for item in items:
                    if item.error:
                        record(result_for(row, root, item, status="rejected", reason=item.error))
                supported = [item for item in items if not item.error]
                if not supported:
                    directories += 1
                    continue
                try:
                    actor = actor_for(actor.username)
                    with transaction.atomic():
                        target, details = resolve_target(row, values, actor)
                        tag_ids = resolve_tags(values[-1], create_missing_tags)
                except Exception as error:
                    for item in supported:
                        record(
                            result_for(
                                row,
                                root,
                                item,
                                status="failed",
                                reason=failure_reason(error),
                                retryable="true",
                            )
                        )
                    directories += 1
                    continue
                if job is None:
                    job = ImportJob.objects.create(
                        owner=actor,
                        root_alias=alias,
                        subdirectory=subpath,
                        is_sensitive=True,
                        state="running",
                    )
                for item in supported:
                    notify("ingestion")
                    record(
                        import_file(
                            row,
                            item,
                            root=root,
                            managed=managed,
                            target=target,
                            details=details,
                            actor=actor,
                            job=job,
                            tag_ids=tag_ids,
                            progress=notify,
                        )
                    )
                directories += 1
                notify("resolving_targets")
            completed = True
        finally:
            if job:
                job.completed_at = timezone.now()
                job.scanned = sum(totals.values())
                job.imported = totals["imported"]
                job.duplicates = totals["matched"] + totals["already_completed"]
                job.errors = totals["partial"] + totals["failed"]
                job.skipped = totals["rejected"] + totals["skipped"]
                job.state = "complete" if completed and not job.errors else "failed"
                job.error_code = "" if completed else "interrupted"
                job.save()
    return {
        **totals,
        "estimated_copy_bytes": bytes_needed,
        "free_bytes": free,
        "processed_directories": directories,
    }
