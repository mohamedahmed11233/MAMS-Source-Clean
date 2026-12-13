from django.apps import apps
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import User
from apps.users.permissions import IsAdministrator
from apps.users.serializers import StrictFieldsMixin

from .context import write_audit
from .models import AccessPolicy, AuditEvent, BackupRun, ObjectGrant, RecycleEntry, StorageAlert
from .operations import storage_status
from .recycle import restore

TARGETS = ["assets.asset", "assets.category", "assets.tag", "projects.project"]


class GrantInput(StrictFieldsMixin, serializers.Serializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    can_view = serializers.BooleanField(default=True)
    can_edit = serializers.BooleanField(default=False)
    can_download = serializers.BooleanField(default=False)
    can_preview = serializers.BooleanField(default=False)

    def validate(self, data):
        if not data["can_view"] and any(
            data[name] for name in ("can_edit", "can_download", "can_preview")
        ):
            raise serializers.ValidationError("Additional capabilities require view access.")
        return data


class PolicyInput(StrictFieldsMixin, serializers.Serializer):
    resource = serializers.ChoiceField(choices=TARGETS)
    object_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    restricted = serializers.BooleanField(default=True)
    grants = GrantInput(many=True, max_length=500)

    def validate_grants(self, values):
        if len({row["user"].pk for row in values}) != len(values):
            raise serializers.ValidationError("Do not repeat a user.")
        return values


class PolicyView(APIView):
    permission_classes = [IsAdministrator]

    def get(self, request):
        resource = serializers.ChoiceField(choices=TARGETS).run_validation(
            request.query_params.get("resource")
        )
        object_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
            request.query_params.get("object_id")
        )
        policy = AccessPolicy.objects.filter(resource=resource, object_id=object_id).first()
        return Response(
            {
                "restricted": policy.restricted if policy else False,
                "grants": list(
                    policy.grants.values(
                        "user", "can_view", "can_edit", "can_download", "can_preview"
                    )
                )
                if policy
                else [],
            }
        )

    def post(self, request):
        data = PolicyInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        with transaction.atomic():
            model = apps.get_model(values["resource"])
            if not model.objects.select_for_update().filter(pk=values["object_id"]).exists():
                raise serializers.ValidationError("Target is not available.")
            policy, _ = AccessPolicy.objects.get_or_create(
                resource=values["resource"], object_id=values["object_id"]
            )
            policy.restricted = values["restricted"]
            policy.save()
            previous_grants = list(
                policy.grants.values("user", "can_view", "can_edit", "can_download", "can_preview")
            )
            policy.grants.all().delete()
            for grant in values["grants"]:
                ObjectGrant.objects.create(policy=policy, **grant)
            write_audit(
                "permissions_changed",
                policy.resource,
                policy.object_id,
                actor=request.user,
                details={
                    "restricted": policy.restricted,
                    "before": previous_grants,
                    "after": [{**grant, "user": grant["user"].pk} for grant in values["grants"]],
                },
            )
        request._request.acl_cache = None
        return Response({"updated": True})


class AuditSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "actor",
            "actor_username",
            "correlation",
            "action",
            "resource",
            "object_id",
            "object_key",
            "status",
            "details",
            "created_at",
        ]


class AuditViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdministrator]
    serializer_class = AuditSerializer

    def get_queryset(self):
        query = AuditEvent.objects.select_related("actor").all()
        for key in ("resource", "action", "object_key"):
            if key in self.request.query_params:
                value = serializers.CharField(max_length=100).run_validation(
                    self.request.query_params[key]
                )
                query = query.filter(**{key: value})
        for key in ("object_id", "actor"):
            if key in self.request.query_params:
                value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
                    self.request.query_params[key]
                )
                query = query.filter(**{key: value})
        for key, lookup in (("from", "created_at__gte"), ("to", "created_at__lte")):
            if key in self.request.query_params:
                query = query.filter(
                    **{
                        lookup: serializers.DateTimeField().run_validation(
                            self.request.query_params[key]
                        )
                    }
                )
        return query


class RecycleSerializer(serializers.ModelSerializer):
    label = serializers.SerializerMethodField()

    class Meta:
        model = RecycleEntry
        fields = ["id", "resource", "object_id", "label", "deleted_by", "deleted_at", "expires_at"]

    def get_label(self, item):
        instance = apps.get_model(item.resource).all_objects.filter(pk=item.object_id).first()
        return next(
            (
                getattr(instance, field)
                for field in ("original_filename", "name", "title")
                if hasattr(instance, field)
            ),
            f"{item.resource} #{item.object_id}",
        )


class RecycleViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdministrator]
    serializer_class = RecycleSerializer
    queryset = RecycleEntry.objects.filter(restored_at__isnull=True, purged_at__isnull=True)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        if request.data:
            raise serializers.ValidationError("No payload required.")
        item = self.get_object()
        restore(item.pk, request.user)
        return Response({"restored": True})


class BackupSerializer(serializers.ModelSerializer):
    class Meta:
        model = BackupRun
        fields = ["id", "state", "error_code", "created_at", "completed_at", "manifest"]


class BackupViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAdministrator]
    serializer_class = BackupSerializer
    queryset = BackupRun.objects.all()

    @action(detail=False, methods=["post"])
    def run(self, request):
        if request.data:
            raise serializers.ValidationError("No payload required.")
        from .backup import root
        from .tasks import backup_now

        root()
        try:
            backup_now.apply_async(args=[request.user.pk], retry=False)
        except Exception:
            return Response(
                {"detail": "Backup queue is unavailable; use the documented operator command."},
                status=503,
            )
        return Response({"queued": True}, status=202)


class StorageView(APIView):
    permission_classes = [IsAdministrator]

    def get(self, request):
        result = storage_status()
        result["alerts"] = list(
            StorageAlert.objects.filter(acknowledged_at__isnull=True).values(
                "id", "kind", "percent", "created_at"
            )[:100]
        )
        return Response(result)

    def post(self, request):
        if set(request.data) != {"acknowledge"}:
            raise serializers.ValidationError("Choose one alert to acknowledge.")
        value = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(
            request.data["acknowledge"]
        )
        StorageAlert.objects.filter(pk=value).update(acknowledged_at=timezone.now())
        write_audit(
            "storage_alert_acknowledged", "security.storagealert", value, actor=request.user
        )
        return Response({"acknowledged": True})
