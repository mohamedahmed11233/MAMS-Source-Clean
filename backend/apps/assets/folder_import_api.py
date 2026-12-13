from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from django.http import HttpResponse
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from apps.projects.models import Project
from apps.users.permissions import IsAdministrator
from apps.users.serializers import StrictFieldsMixin

from . import folder_import as jobs
from . import import_plan as engine
from .media_views import NoStoreMixin


class Conflict(APIException):
    status_code = 409
    default_detail = "تغيّرت المهمة. حدّث الصفحة قبل المتابعة."


class ScanInput(StrictFieldsMixin, serializers.Serializer):
    root_alias = serializers.CharField(max_length=100)
    subpath = serializers.CharField(
        max_length=500, allow_blank=True, default="", trim_whitespace=False
    )
    hashed = serializers.BooleanField(default=False)
    mapping = serializers.JSONField(default=lambda: {"rules": []})

    def validate_mapping(self, value):
        if not isinstance(value, dict) or len(str(value)) > 16000:
            raise ValidationError("قواعد الربط غير صالحة أو كبيرة جدًا.")
        return value


class ReviewFields(StrictFieldsMixin, serializers.Serializer):
    action = serializers.ChoiceField(choices=engine.ROWS, required=False)
    create_project = serializers.ChoiceField(choices=["true", "false"], required=False)
    project_name = serializers.CharField(max_length=200, allow_blank=True, required=False)
    project_type = serializers.ChoiceField(choices=Project.Type.values, required=False)
    occurrence_title = serializers.CharField(max_length=200, allow_blank=True, required=False)
    occurrence_date = serializers.RegexField(
        r"\A(?:[0-9]{4}-[0-9]{2}-[0-9]{2})?\Z", allow_blank=True, required=False
    )
    tags = serializers.CharField(max_length=4000, allow_blank=True, required=False)
    sensitive = serializers.ChoiceField(choices=["true", "false"], required=False)
    notes = serializers.CharField(max_length=4000, allow_blank=True, required=False)


class Edit(StrictFieldsMixin, serializers.Serializer):
    index = serializers.IntegerField(min_value=0)
    changes = ReviewFields()


class SavedReview(StrictFieldsMixin, serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    edits = Edit(many=True, allow_empty=False, max_length=100)


class ValidatePlan(StrictFieldsMixin, serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    create_missing_tags = serializers.BooleanField(default=False)


class ConfirmPlan(StrictFieldsMixin, serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    validation_id = serializers.RegexField(r"\A[0-9a-f]{32}\Z")
    confirmed = serializers.BooleanField()


class Retry(StrictFieldsMixin, serializers.Serializer):
    request_id = serializers.UUIDField()
    files = serializers.ListField(
        child=serializers.CharField(max_length=8192, trim_whitespace=False),
        max_length=100,
        default=list,
    )


def parse(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def page_data(items, request, *, size=20):
    page = serializers.IntegerField(min_value=1, max_value=100_000).run_validation(
        request.query_params.get("page", 1)
    )
    start = (page - 1) * size
    return {
        "count": len(items),
        "page": page,
        "next": start + size < len(items),
        "results": items[start : start + size],
    }


def export(data, kind):
    response = HttpResponse(data, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="folder-import-{kind}.csv"'
    return response


class FolderImportViewSet(NoStoreMixin, viewsets.ViewSet):
    permission_classes = [IsAdministrator]
    lookup_value_regex = "[0-9a-fA-F-]{36}"

    def get_job(self, pk):
        return jobs.read_job(pk, self.request.user.pk)

    @action(detail=False, methods=["get"])
    def roots(self, request):
        return Response({"roots": sorted(settings.MEDIA_IMPORT_ROOTS)})

    @action(detail=False, methods=["get"])
    def directories(self, request):
        alias = serializers.CharField(max_length=100).run_validation(
            request.query_params.get("root_alias", "")
        )
        subpath = serializers.CharField(
            max_length=500, allow_blank=True, trim_whitespace=False
        ).run_validation(request.query_params.get("subpath", ""))
        data = jobs.browse(alias, subpath)
        directories = data.pop("directories")
        return Response({**data, **page_data(directories, request, size=50)})

    def list(self, request):
        return Response(page_data(jobs.history(request.user), request))

    def retrieve(self, request, pk=None):
        return Response(jobs.public_job(jobs.detect_interruption(self.get_job(pk))))

    def create(self, request):
        data = parse(ScanInput, request.data)
        try:
            job = jobs.create_scan(request.user, data)
        except CommandError as error:
            raise ValidationError(str(error)) from error
        jobs.dispatch(job)
        return Response(jobs.public_job(self.get_job(job["id"])), status=202)

    @action(detail=True, methods=["get", "patch"])
    def review(self, request, pk=None):
        if request.method == "PATCH":
            payload = parse(SavedReview, request.data)
            with transaction.atomic():
                engine.lock_identity("folder-import-state", jobs.normalized_id(pk))
                job = self.get_job(pk)
                if (
                    job["revision"] != payload["revision"]
                    or job["status"] in jobs.ACTIVE
                    or job["attempt"]
                ):
                    raise Conflict()
                jobs.update_review(job, payload["edits"])
            return Response(jobs.public_job(job))
        job = self.get_job(pk)
        rows = jobs.review_rows(job)
        filters = request.query_params
        matches = []
        for index, row in enumerate(rows):
            if any(
                filters.get(key) and filters[key] != row[key]
                for key in ("action", "needs_review", "sensitive")
            ):
                continue
            if filters.get("project", "").casefold() not in row["project_name"].casefold():
                continue
            matches.append(
                {
                    key: value
                    for key, value in row.items()
                    if key not in {"inventory_sha256", "hashed", "schema_version", "root_alias"}
                }
                | {"index": index}
            )
        return Response(page_data(matches, request))

    @action(detail=True, methods=["post"], url_path="validate-plan")
    def validate_plan(self, request, pk=None):
        data = parse(ValidatePlan, request.data)
        with transaction.atomic():
            engine.lock_identity("folder-import-state", jobs.normalized_id(pk))
            job = self.get_job(pk)
            if (
                job["revision"] != data["revision"]
                or job["status"] in jobs.ACTIVE
                or job["attempt"]
            ):
                raise Conflict()
            jobs.review_rows(job)
            job.update(create_missing_tags=data["create_missing_tags"], confirmation=None)
            jobs.queue(job, "validate")
        jobs.dispatch(job)
        return Response(jobs.public_job(self.get_job(pk)), status=202)

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        data = parse(ConfirmPlan, request.data)
        if not data["confirmed"]:
            raise ValidationError("أكد الاستيراد قبل البدء.")
        with transaction.atomic():
            engine.lock_identity("folder-import-state", jobs.normalized_id(pk))
            job = self.get_job(pk)
            if (
                job["revision"] != data["revision"]
                or job.get("validated_token") != data["validation_id"]
            ):
                raise Conflict()
            # Repeated Submit and network retries return the same job and attempt.
            if job["attempt"]:
                return Response(jobs.public_job(job), status=202)
            if job["status"] != "validated":
                raise Conflict("تحقق من الخطة أولًا.")
            job.update(attempt=1, progress=None, retry_files=None, completed_at=None)
            jobs.queue(job, "apply")
        jobs.dispatch(job)
        return Response(jobs.public_job(self.get_job(pk)), status=202)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        data = parse(Retry, request.data)
        request_id = str(data["request_id"])
        with transaction.atomic():
            engine.lock_identity("folder-import-state", jobs.normalized_id(pk))
            job = self.get_job(pk)
            if request_id in job.get("retry_requests", []):
                return Response(jobs.public_job(job), status=202)
            if job["status"] not in {"failed", "queue_failed", "complete_with_issues"}:
                raise Conflict()
            if job["status"] == "queue_failed" or job["operation"] == "scan":
                if data["files"]:
                    raise ValidationError("أعد محاولة المهمة من دون اختيار ملفات.")
            elif job["operation"] == "apply":
                requested = set(data["files"])
                available = {
                    row["relative_path"]: row["folder_path"]
                    for row in jobs.latest_results(job)
                    if row["status"] in {"partial", "failed"} and row["retryable"] == "true"
                }
                if requested and requested.issubset(available):
                    selected = {}
                    for relative in sorted(requested):
                        selected.setdefault(available[relative], []).append(relative)
                    job["retry_files"] = selected
                elif not requested and job.get("interrupted"):
                    job["retry_files"] = None
                else:
                    raise ValidationError("اختر ملفات صالحة لإعادة المحاولة أو نفّذ مسحًا جديدًا.")
                job.update(attempt=job["attempt"] + 1, progress=None)
            else:
                raise ValidationError("راجع الخطة وتحقق منها مجددًا.")
            job.setdefault("retry_requests", []).append(request_id)
            job["completed_at"] = None
            jobs.queue(job, job["operation"])
        jobs.dispatch(job)
        return Response(jobs.public_job(self.get_job(pk)), status=202)

    def read_results(self, request, job):
        if "attempt" in request.query_params:
            attempt = serializers.IntegerField(min_value=1).run_validation(
                request.query_params["attempt"]
            )
            return jobs.result_rows(job, attempt)
        return jobs.latest_results(job)

    @action(detail=True, methods=["get"])
    def results(self, request, pk=None):
        job = self.get_job(pk)
        query = request.query_params.get("q", "").casefold()
        status = request.query_params.get("status")
        rows = [
            row
            for row in jobs.with_processing(job, self.read_results(request, job), request.user)
            if (not status or row["status"] == status)
            and query in (row["relative_path"] + " " + row["folder_path"]).casefold()
        ]
        return Response(page_data(rows, request))

    @action(detail=True, methods=["get"], url_path="export-plan")
    def export_plan(self, request, pk=None):
        job = self.get_job(pk)
        return export(jobs.csv_export(jobs.review_rows(job), engine.PLAN_FIELDS), "review")

    @action(detail=True, methods=["get"], url_path="export-results")
    def export_results(self, request, pk=None):
        job = self.get_job(pk)
        rows = jobs.with_processing(job, self.read_results(request, job), request.user)
        return export(
            jobs.csv_export(rows, [*engine.RESULT_FIELDS, "project_name", "occurrence_title"]),
            "results",
        )
