from rest_framework import serializers

from .models import Candle, CorporateAction, Instrument


class InstrumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Instrument
        fields = [
            "id",
            "symbol",
            "name",
            "market",
            "exchange",
            "base_currency",
            "quote_currency",
            "tick_size",
            "lot_size",
            "contract_size",
            "timezone",
            "is_active",
            "metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CorporateActionSerializer(serializers.ModelSerializer):
    instrument_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CorporateAction
        fields = [
            "id",
            "instrument_id",
            "action_type",
            "status",
            "ex_date",
            "record_date",
            "pay_date",
            "amount",
            "ratio",
            "currency",
            "metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CandleSerializer(serializers.ModelSerializer):
    instrument_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Candle
        fields = [
            "instrument_id",
            "timeframe",
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "source",
            "revision",
        ]
        read_only_fields = fields
