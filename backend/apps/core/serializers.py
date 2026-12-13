from rest_framework import serializers

from apps.users.serializers import StrictFieldsMixin

from .access import can_view_record, is_administrator, visible_classified
from .records import save_record


class CoreSerializer(StrictFieldsMixin, serializers.ModelSerializer):
    def create(self, validated_data):
        return save_record(
            model=self.Meta.model,
            data=validated_data,
            actor=self.context["request"].user,
            defaults=self.context.get("creation_defaults", {}),
        )

    def update(self, instance, validated_data):
        return save_record(
            model=self.Meta.model,
            instance=instance,
            data=validated_data,
            actor=self.context["request"].user,
        )

    def validate_is_sensitive(self, value):
        if not is_administrator(self.context["request"].user) and (
            (self.instance is None and value)
            or (self.instance is not None and self.instance.is_sensitive != value)
        ):
            raise serializers.ValidationError(
                "Only administrators may classify restricted records."
            )
        return value

    def visible_ids(self, instance, relation):
        records = getattr(instance, relation).all()
        user = self.context["request"].user
        return [record.pk for record in records if can_view_record(record, user)]


class ClassifiedRelatedField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        return visible_classified(super().get_queryset(), self.context["request"].user)
