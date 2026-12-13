from copy import deepcopy

from django.db import transaction
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assets.models import Asset
from apps.assets.serializers import AssetSerializer
from apps.core.access import can_access, is_administrator, visible_classified
from apps.projects.models import Project
from apps.security.context import write_audit
from apps.users.permissions import IsAdministrator
from apps.users.serializers import StrictFieldsMixin

from .models import DashboardLayout

DEFAULTS = {
    "welcome_text": "مرحبًا،",
    "recent_title": "أحدث المواد المضافة",
    "quick_title": "الوصول السريع",
    "quick_subtitle": "اختصارات النظام",
    "projects_title": "مشاريع قيد العمل",
    "show_recent": True,
    "show_shortcuts": True,
    "show_projects": True,
    "project_mode": "automatic",
    "projects": [],
    "entrance_mode": "automatic",
    "entrance_assets": [],
    "shortcuts": [
        {
            "to": "/library",
            "title": "مكتبة الوسائط",
            "subtitle": "تصفّح الأصول وابحث في المواد المتاحة",
            "image_asset": None,
        },
        {
            "to": "/workflows",
            "title": "المشاريع والإنتاج",
            "subtitle": "الإصدارات والمراجعة والتسليم",
            "image_asset": None,
        },
        {
            "to": "/calendar",
            "title": "تقويم العمل",
            "subtitle": "المناسبات ومواعيد المشروعات",
            "image_asset": None,
        },
    ],
}


class ImageReference(StrictFieldsMixin, serializers.Serializer):
    image_asset = serializers.IntegerField(min_value=1, allow_null=True, default=None)

    def validate_image_asset(self, value):
        if (
            value is not None
            and not Asset.objects.filter(pk=value, media_type__in=["image", "video"]).exists()
        ):
            raise serializers.ValidationError("Choose an available image or video.")
        return value


class ShortcutInput(ImageReference):
    to = serializers.ChoiceField(
        choices=[
            "/library",
            "/workflows",
            "/calendar",
            "/upload",
            "/deliveries",
            "/profile",
            "/security",
            "/users",
        ]
    )
    title = serializers.CharField(max_length=100)
    subtitle = serializers.CharField(max_length=250, allow_blank=True)


class ProjectCardInput(ImageReference):
    project = serializers.IntegerField(min_value=1)
    note = serializers.CharField(max_length=250, allow_blank=True)

    def validate_project(self, value):
        if not Project.objects.filter(pk=value).exists():
            raise serializers.ValidationError("Choose an available project.")
        return value


class SettingsInput(StrictFieldsMixin, serializers.Serializer):
    entrance_mode = serializers.ChoiceField(choices=["automatic", "selected"], default="automatic")
    entrance_assets = serializers.ListField(
        child=serializers.IntegerField(min_value=1), max_length=12, default=list
    )

    def validate_entrance_assets(self, values):
        if len(values) != len(set(values)) or Asset.objects.filter(
            pk__in=values, media_type__in=["image", "video"]
        ).count() != len(values):
            raise serializers.ValidationError("Choose distinct available images or videos.")
        return values

    welcome_text = serializers.CharField(max_length=100, allow_blank=True)
    recent_title = serializers.CharField(max_length=100)
    quick_title = serializers.CharField(max_length=100)
    quick_subtitle = serializers.CharField(max_length=150, allow_blank=True)
    projects_title = serializers.CharField(max_length=100)
    show_recent = serializers.BooleanField()
    show_shortcuts = serializers.BooleanField()
    show_projects = serializers.BooleanField()
    project_mode = serializers.ChoiceField(choices=["automatic", "selected"])
    shortcuts = ShortcutInput(many=True, max_length=8)
    projects = ProjectCardInput(many=True, max_length=6)

    def validate_projects(self, values):
        ids = [value["project"] for value in values]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Choose each project once.")
        return values


class LayoutInput(StrictFieldsMixin, serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=0)
    settings = SettingsInput()


def presentation(record, request):
    values = deepcopy(DEFAULTS)
    if record:
        values.update(deepcopy(record.settings))
    user = request.user
    projects = visible_classified(Project.objects.all(), user).filter(
        pk__in=[item["project"] for item in values["projects"]]
    )
    project_data = {
        item.pk: {
            "id": item.pk,
            "name": item.name,
            "status": item.status,
            "production_status": item.production_status,
            "updated_at": item.updated_at,
        }
        for item in projects
    }
    values["projects"] = [item for item in values["projects"] if item["project"] in project_data]
    if not is_administrator(user):
        excluded = {"/security", "/users"}
        if user.effective_role == "viewer":
            excluded.add("/upload")
        values["shortcuts"] = [item for item in values["shortcuts"] if item["to"] not in excluded]
    cards = values["shortcuts"] + values["projects"]
    assets = visible_classified(Asset.objects.all(), user).filter(
        pk__in=[item["image_asset"] for item in cards if item["image_asset"]]
    )
    images = {}
    for asset in assets:
        if can_access(asset, user, "preview"):
            data = AssetSerializer(asset, context={"request": request}).data
            url = data["thumbnail_url"] or (
                data["preview_url"] if asset.media_type == "image" else None
            )
            images[asset.pk] = {
                "id": asset.pk,
                "original_filename": asset.original_filename,
                "url": url,
            }
    for card in cards:
        if card["image_asset"] not in images and not is_administrator(user):
            card["image_asset"] = None
    entrance_media = {}
    for asset in visible_classified(Asset.objects.all(), user).filter(
        pk__in=values["entrance_assets"], media_type__in=["image", "video"]
    ):
        if can_access(asset, user, "preview"):
            data = AssetSerializer(asset, context={"request": request}).data
            entrance_media[asset.pk] = {key: data[key] for key in (
                "id", "original_filename", "media_type", "thumbnail_url", "preview_url"
            )}
    if not is_administrator(user):
        values["entrance_assets"] = [pk for pk in values["entrance_assets"] if pk in entrance_media]
    return {
        "settings": values,
        "revision": record.revision if record else 0,
        "projects": list(project_data.values()),
        "images": list(images.values()),
        "entrance_media": [entrance_media[pk] for pk in values["entrance_assets"] if pk in entrance_media],
    }


class DashboardLayoutView(APIView):
    def get_permissions(self):
        return (
            [IsAuthenticated()]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else [IsAdministrator()]
        )

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get(self, request):
        return Response(presentation(DashboardLayout.objects.filter(pk=1).first(), request))

    def put(self, request):
        data = LayoutInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            DashboardLayout.objects.get_or_create(pk=1, defaults={"settings": deepcopy(DEFAULTS)})
            record = DashboardLayout.objects.select_for_update().get(pk=1)
            if record.revision != data.validated_data["expected_revision"]:
                return Response({"detail": "Dashboard changed. Reload before saving."}, status=409)
            record.settings = data.validated_data["settings"]
            record.revision += 1
            record.save()
            write_audit("dashboard_updated", "core.dashboardlayout", record.pk, actor=request.user)
        return Response(presentation(record, request))
