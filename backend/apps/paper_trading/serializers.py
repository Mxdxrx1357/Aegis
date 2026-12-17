from decimal import Decimal

from rest_framework import serializers

from .models import PaperAccount, PaperFill, PaperOrder


class PaperFillSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaperFill
        fields = ["id", "quantity", "price", "fee", "filled_at"]
        read_only_fields = fields


class PaperOrderSerializer(serializers.ModelSerializer):
    instrument_id = serializers.UUIDField(read_only=True)
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    fills = PaperFillSerializer(many=True, read_only=True)

    class Meta:
        model = PaperOrder
        fields = [
            "id",
            "account_id",
            "instrument_id",
            "instrument_symbol",
            "side",
            "order_type",
            "quantity",
            "limit_price",
            "status",
            "reject_reason",
            "filled_at",
            "fills",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaperAccountSerializer(serializers.ModelSerializer):
    workspace_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = PaperAccount
        fields = [
            "id",
            "workspace_id",
            "name",
            "base_currency",
            "initial_cash",
            "cash",
            "fee_rate",
            "is_active",
            "created_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaperAccountCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    initial_cash = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, default=Decimal("10000")
    )
    base_currency = serializers.CharField(max_length=12, required=False, default="USD")
    fee_rate = serializers.DecimalField(
        max_digits=10, decimal_places=8, required=False, default=Decimal("0.001")
    )


class PaperOrderCreateSerializer(serializers.Serializer):
    instrument_id = serializers.UUIDField()
    side = serializers.ChoiceField(choices=PaperOrder.Side.choices)
    order_type = serializers.ChoiceField(
        choices=PaperOrder.OrderType.choices, required=False, default=PaperOrder.OrderType.MARKET
    )
    quantity = serializers.DecimalField(max_digits=36, decimal_places=12)
    limit_price = serializers.DecimalField(
        max_digits=28, decimal_places=10, required=False, allow_null=True
    )
