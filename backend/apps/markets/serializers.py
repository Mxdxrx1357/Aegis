from rest_framework import serializers

from .adapters.registry import providers_for
from .models import Candle, CorporateAction, Instrument


class InstrumentSerializer(serializers.ModelSerializer):
    available_timeframes = serializers.SerializerMethodField()

    def get_available_timeframes(self, obj) -> list[str]:
        """Timeframes a market data provider can actually serve for this instrument.

        Equities, for example, are daily-only through the Yahoo and Stooq
        adapters, while crypto pairs support every intraday timeframe. The
        chart uses this list so it never asks for candles nobody can supply.
        """
        return [
            timeframe
            for timeframe in Candle.Timeframe.values
            if providers_for(
                market=obj.market, timeframe=timeframe, exchange=obj.exchange
            )
        ]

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
            "available_timeframes",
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
