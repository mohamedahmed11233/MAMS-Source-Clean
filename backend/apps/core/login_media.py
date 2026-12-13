from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.delivery import private_file_response
from apps.assets.media import probe, validate_media
from apps.assets.storage import MediaStore
from apps.security.context import write_audit
from apps.users.permissions import IsAdministrator

from .models import DashboardLayout, LoginMedia

FORMATS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}


def limit():
    return min(settings.MEDIA_MAX_DIRECT_BYTES, 200 * 1024 * 1024)


def items(admin=False):
    return [
        dict(
            id=str(item.pk),
            media_type=item.media_type,
            src=f"/api/login-media/{item.pk}/content/",
            **({"name": item.name, "size_bytes": item.size_bytes} if admin else {}),
        )
        for item in LoginMedia.objects.filter(active=True)
    ]


class PublicLoginMediaView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, pk=None):
        if pk is not None:
            item = get_object_or_404(LoginMedia, pk=pk, active=True)
            return private_file_response(
                request,
                key=item.storage_key,
                mime=item.mime,
                filename="login-media" + Path(item.name).suffix.lower(),
            )
        response = Response({"items": items()})
        response["Cache-Control"] = "no-store"
        return response


class LoginUploadInput(serializers.Serializer):
    file = serializers.FileField()


class LoginOrderInput(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), max_length=12)


class AdminLoginMediaView(APIView):
    permission_classes = [IsAdministrator]

    def get(self, request):
        return Response(
            {"items": items(True), "max_bytes": limit(), "formats": list(FORMATS), "max_files": 12}
        )

    def post(self, request):
        data = LoginUploadInput(data=request.data)
        data.is_valid(raise_exception=True)
        file = data.validated_data["file"]
        suffix = Path(file.name).suffix.lower()
        if suffix not in FORMATS or file.size > limit():
            raise ValidationError({"file": "Unsupported format or file size."})
        store = MediaStore()
        key, path, size = store.stage(file, limit())
        published = None
        try:
            kind = validate_media(path, file.name)
            if kind == "video":
                info = probe(path)
                allowed = {"h264"} if suffix == ".mp4" else {"vp8", "vp9", "av1"}
                if not any(
                    s.get("codec_type") == "video" and s.get("codec_name") in allowed
                    for s in info.get("streams", [])
                ):
                    raise ValidationError({"file": "Use H.264 MP4 or VP8/VP9/AV1 WebM."})
            with transaction.atomic():
                DashboardLayout.objects.get_or_create(pk=1)
                DashboardLayout.objects.select_for_update().get(pk=1)
                if LoginMedia.objects.filter(active=True).count() >= 12:
                    raise ValidationError({"file": "At most 12 login media files."})
                # Stored in a separate namespace; no archive ingestion or duplicate lookup.
                published, target = store.allocate("login-artwork", suffix)
                with path.open("rb") as source, target.open("wb") as destination:
                    import shutil

                    shutil.copyfileobj(source, destination)
                item = LoginMedia.objects.create(
                    name=file.name,
                    storage_key=published,
                    mime=FORMATS[suffix],
                    media_type=kind,
                    size_bytes=size,
                    position=LoginMedia.objects.filter(active=True).count(),
                )
                write_audit("login_media_published", "core.loginmedia", item.pk, actor=request.user)
        except Exception:
            if published:
                store.path(published).unlink(missing_ok=True)
            raise
        finally:
            store.remove_staging(key)
        return Response({"items": items(True)}, status=201)

    def put(self, request):
        data = LoginOrderInput(data=request.data)
        data.is_valid(raise_exception=True)
        ids = data.validated_data["ids"]
        with transaction.atomic():
            DashboardLayout.objects.get_or_create(pk=1)
            DashboardLayout.objects.select_for_update().get(pk=1)
            current = set(LoginMedia.objects.filter(active=True).values_list("pk", flat=True))
            if len(ids) != len(set(ids)) or set(ids) != current:
                raise ValidationError({"ids": "Reload media and submit each active file once."})
            for position, pk in enumerate(ids):
                LoginMedia.objects.filter(pk=pk).update(position=position)
            write_audit("login_media_reordered", "core.loginmedia", actor=request.user)
        return Response({"items": items(True)})

    def delete(self, request, pk):
        with transaction.atomic():
            DashboardLayout.objects.get_or_create(pk=1)
            DashboardLayout.objects.select_for_update().get(pk=1)
            item = get_object_or_404(LoginMedia, pk=pk, active=True)
            item.active = False
            item.save(update_fields=["active"])
            write_audit("login_media_unpublished", "core.loginmedia", item.pk, actor=request.user)
        return Response(status=204)
