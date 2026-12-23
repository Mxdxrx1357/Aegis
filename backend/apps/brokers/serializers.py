from rest_framework import serializers

from .models import BrokerConnection, BrokerOrder


class BrokerConnectionSerializer(serializers.ModelSerializer):
    workspace_id = serializers.UUIDField(read_only=True)
    created_by_email = serializers.EmailField(
        source="created_by.email", read_only=True, allow_null=True
    )

    class Meta:
        model = BrokerConnection
        fields = [
            "id",
            "workspace_id",
            "name",
            "provider",
            "mode",
            "base_url",
            "status",
            "last_error",
            "last_checked_at",
            "is_active",
            "created_by_email",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BrokerConnectionCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    provider = serializers.ChoiceField(choices=BrokerConnection.PROVIDER_CHOICES)
    mode = serializers.ChoiceField(
        choices=BrokerConnection.MODE_CHOICES, required=False
    )
    base_url = serializers.URLField(required=False, allow_blank=True)
    credentials = serializers.DictField(required=False)


class BrokerOrderSerializer(serializers.ModelSerializer):
    connection_id = serializers.UUIDField(read_only=True)
    instrument_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = BrokerOrder
        fields = [
            "id",
            "connection_id",
            "instrument_id",
            "symbol",
            "side",
            "order_type",
            "quantity",
            "limit_price",
            "status",
            "broker_order_id",
            "filled_quantity",
            "filled_price",
            "error",
            "submitted_at",
            "filled_at",
            "canceled_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class BrokerOrderCreateSerializer(serializers.Serializer):
    instrument_id = serializers.UUIDField(required=False, allow_null=True)
    symbol = serializers.CharField(required=False, allow_blank=True, max_length=40)
    side = serializers.ChoiceField(choices=BrokerOrder.SIDE_CHOICES)
    order_type = serializers.ChoiceField(choices=BrokerOrder.TYPE_CHOICES)
    quantity = serializers.DecimalField(max_digits=24, decimal_places=8)
    limit_price = serializers.DecimalField(
        max_digits=24, decimal_places=8, required=False, allow_null=True
    )
