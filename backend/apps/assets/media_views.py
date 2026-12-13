from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.cache import patch_cache_control
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.access import can_access
from apps.users.permissions import IsAdministrator, IsEditorOrAdministrator

from .delivery import private_file_response
from .importing import create_import
from .ingestion import ingest_stream
from .media_serializers import (
    BulkUploadSerializer,
    CreateUploadSerializer,
    ImportCreateSerializer,
    ImportJobSerializer,
    SingleUploadSerializer,
    UploadOptionsSerializer,
    UploadSessionSerializer,
    options_json,
)
from .models import Asset, ImportJob
from .serializers import AssetSerializer
from .storage import MediaStore, StorageUnavailable, checksum
from .tasks import dispatch_processing
from .uploads import (
    UploadConflict,
    append_chunk,
    cancel_session,
    create_session,
    finish_session,
    sessions_for,
)


def upload_result(asset, duplicate, context):
    return {"duplicate": duplicate, "asset": AssetSerializer(asset, context=context).data}


class NoStoreMixin:
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        patch_cache_control(response, private=True, no_store=True)
        return response


class MediaAssetActions(NoStoreMixin):
    @action(
        detail=False,
        methods=["post"],
        url_path="upload",
        permission_classes=[IsEditorOrAdministrator],
    )
    def upload(self, request):
        serializer = SingleUploadSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        stream = data.pop("file")
        asset, duplicate = ingest_stream(
            stream=stream, filename=stream.name, actor=request.user, options=data
        )
        return Response(
            upload_result(asset, duplicate, self.get_serializer_context()),
            status=200 if duplicate else 201,
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="bulk-upload",
        permission_classes=[IsEditorOrAdministrator],
    )
    def bulk_upload(self, request):
        serializer = BulkUploadSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        files = data.pop("files")
        results = []
        from django.core.exceptions import ValidationError as ModelValidationError
        from rest_framework.exceptions import APIException

        for index, stream in enumerate(files):
            try:
                asset, duplicate = ingest_stream(
                    stream=stream, filename=stream.name, actor=request.user, options=data
                )
                results.append(
                    {
                        "index": index,
                        "status": 200 if duplicate else 201,
                        **upload_result(asset, duplicate, self.get_serializer_context()),
                    }
                )
            except (APIException, ModelValidationError) as error:
                results.append(
                    {
                        "index": index,
                        "status": getattr(error, "status_code", 400),
                        "error": "File could not be accepted.",
                    }
                )
        return Response({"results": results}, status=207)

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def download(self, request, pk=None):
        asset = self.get_object()
        if not asset.storage_key:
            raise NotFound("No original file is attached.")
        return private_file_response(
            request,
            key=asset.storage_key,
            mime="application/octet-stream",
            filename=asset.original_filename,
            attachment=True,
        )

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def thumbnail(self, request, pk=None):
        asset = self.get_object()
        if asset.thumbnail_key == asset.storage_key and not can_access(
            asset, request.user, "download"
        ):
            raise NotFound()
        if not asset.thumbnail_key:
            raise NotFound("Thumbnail is not available.")
        if asset.integrity_status == "invalid":
            raise UploadConflict("The original failed an integrity check.")
        return private_file_response(
            request, key=asset.thumbnail_key, mime="image/jpeg", filename="thumbnail.jpg"
        )

    @action(detail=True, methods=["get"], permission_classes=[IsAuthenticated])
    def preview(self, request, pk=None):
        asset = self.get_object()
        if asset.integrity_status == "invalid":
            raise UploadConflict("The original failed an integrity check.")
        if asset.processing_status != "ready" or not asset.preview_mime:
            return Response(
                {"detail": "A browser-compatible preview is not available."}, status=415
            )
        key = asset.preview_key if asset.media_type == "image" else asset.storage_key
        if key == asset.storage_key and not can_access(asset, request.user, "download"):
            raise NotFound()
        if not key:
            raise NotFound()
        return private_file_response(
            request,
            key=key,
            mime=asset.preview_mime,
            filename="preview"
            + (".jpg" if asset.media_type == "image" else "." + asset.preview_mime.split("/")[-1]),
        )

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def verify(self, request, pk=None):
        asset = self.get_object()
        if not asset.storage_key:
            raise NotFound("No original file is attached.")
        try:
            actual = checksum(MediaStore().path(asset.storage_key))
            matches = actual == (asset.checksum, asset.size_bytes)
        except FileNotFoundError:
            matches = False
        except OSError as error:
            raise StorageUnavailable() from error
        checked = timezone.now()
        Asset.objects.filter(pk=asset.pk).update(
            integrity_status="valid" if matches else "invalid", integrity_checked_at=checked
        )
        return Response({"matches": matches, "checked_at": checked})

    @action(detail=True, methods=["post"], permission_classes=[IsEditorOrAdministrator])
    def process(self, request, pk=None):
        asset = self.get_object()
        with transaction.atomic():
            asset = Asset.objects.select_for_update().get(pk=asset.pk)
            if not asset.storage_key:
                raise NotFound("No original file is attached.")
            if (
                asset.processing_status == "processing"
                and asset.processing_started_at
                and asset.processing_started_at
                > timezone.now() - timedelta(seconds=settings.MEDIA_TASK_TIME_LIMIT + 60)
            ):
                raise UploadConflict("Processing is already in progress.")
            asset.processing_status, asset.processing_error = "pending", ""
            asset.save()
            transaction.on_commit(lambda: dispatch_processing(asset.pk))
        asset.refresh_from_db()
        return Response(
            AssetSerializer(asset, context=self.get_serializer_context()).data, status=202
        )


class UploadSessionViewSet(
    NoStoreMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsEditorOrAdministrator]
    serializer_class = UploadSessionSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return sessions_for(self.request.user)

    def create(self, request):
        serializer = CreateUploadSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        filename, size = data.pop("filename"), data.pop("size")
        session = create_session(
            actor=request.user, filename=filename, size=size, options=options_json(data)
        )
        return Response(self.get_serializer(session).data, status=201)

    def partial_update(self, request, pk=None):
        self.get_object()  # Scope ownership before reading or touching private storage.
        if request.content_type != "application/octet-stream":
            raise ValidationError("Chunks require application/octet-stream.")
        try:
            offset = int(request.headers.get("Upload-Offset", ""))
            if offset < 0:
                raise ValueError()
        except ValueError as error:
            raise ValidationError("A nonnegative Upload-Offset header is required.") from error
        session = append_chunk(
            session_id=pk, actor=request.user, stream=request.stream, offset=offset
        )
        return Response(self.get_serializer(session).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        existing = self.get_object()
        serializer = UploadOptionsSerializer(
            data=existing.options, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        session = finish_session(
            session_id=pk, actor=request.user, options=serializer.validated_data
        )
        return Response(
            {
                **self.get_serializer(session).data,
                **upload_result(session.asset, session.duplicate, self.get_serializer_context()),
            }
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self.get_object()
        session = cancel_session(session_id=pk, actor=request.user)
        return Response(self.get_serializer(session).data)


class UploadLimitsView(NoStoreMixin, APIView):
    permission_classes = [IsEditorOrAdministrator]

    def get(self, request):
        return Response(
            {
                "max_file_bytes": settings.MEDIA_MAX_FILE_BYTES,
                "max_direct_bytes": settings.MEDIA_MAX_DIRECT_BYTES,
                "chunk_bytes": settings.MEDIA_CHUNK_BYTES,
                "max_bulk_files": settings.MEDIA_MAX_BULK_FILES,
                "max_bulk_bytes": settings.MEDIA_MAX_BULK_BYTES,
                "formats": settings.MEDIA_FORMATS,
            }
        )


class ImportJobViewSet(
    NoStoreMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAdministrator]
    serializer_class = ImportJobSerializer
    queryset = ImportJob.objects.order_by("-created_at", "pk")

    def create(self, request):
        serializer = ImportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = create_import(actor=request.user, data=serializer.validated_data)
        job.refresh_from_db()
        return Response(self.get_serializer(job).data, status=202)

    @action(detail=False, methods=["get"])
    def roots(self, request):
        return Response({"roots": sorted(settings.MEDIA_IMPORT_ROOTS)})
