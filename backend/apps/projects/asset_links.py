from django.db import transaction
from django.utils.crypto import salted_hmac
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.assets.models import Asset
from apps.core.access import can_access, can_view_record
from apps.users.permissions import IsEditorOrAdministrator
from apps.users.serializers import StrictFieldsMixin

from .models import Occurrence
from .workflow_services import lock_project, require_actor


class LinkAssetsInput(StrictFieldsMixin, serializers.Serializer):
    asset_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1),
        max_length=100,
        allow_empty=False,
    )


def asset_links_revision(target, actor, visible_ids):
    ids = ",".join(str(pk) for pk in sorted(visible_ids))
    value = f"{target._meta.label_lower}:{target.pk}:{actor.pk}:{ids}"
    return f'"{salted_hmac("projects.asset_links", value, algorithm="sha256").hexdigest()}"'


def lock_link_target(target, actor):
    if not isinstance(target, Occurrence):
        return lock_project(target.pk, actor)
    lock_project(target.project_id, actor)
    occurrence = Occurrence.objects.select_for_update().filter(pk=target.pk).first()
    if not can_access(occurrence, actor, "edit"):
        raise NotFound()
    return occurrence


@transaction.atomic
def add_asset_links(target, actor, ids):
    target = lock_link_target(target, actor)
    assets = list(Asset.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    if len(assets) != len(ids) or any(not can_view_record(asset, actor) for asset in assets):
        raise ValidationError({"asset_ids": "Invalid relationship."})
    target.assets.add(*assets)
    return assets


class AddAssetLinks:
    @action(
        detail=True,
        methods=["post"],
        url_path="link-assets",
        permission_classes=[IsEditorOrAdministrator],
    )
    def link_assets(self, request, pk=None):
        target = self.get_object()
        payload = LinkAssetsInput(data=request.data)
        payload.is_valid(raise_exception=True)
        ids = list(dict.fromkeys(payload.validated_data["asset_ids"]))
        actor = require_actor(request.user)
        add_asset_links(target, actor, ids)
        return Response({"linked": ids})

    @action(
        detail=True,
        methods=["delete"],
        url_path=r"asset-links/(?P<asset_id>[1-9][0-9]{0,18})",
        permission_classes=[IsEditorOrAdministrator],
    )
    def unlink_asset(self, request, pk=None, asset_id=None):
        target = self.get_object()
        actor = require_actor(request.user)
        with transaction.atomic():
            target = lock_link_target(target, actor)
            asset = target.assets.filter(pk=asset_id).first()
            if not can_view_record(asset, actor):
                raise NotFound()
            target.assets.remove(asset)
        return Response(status=status.HTTP_204_NO_CONTENT)
