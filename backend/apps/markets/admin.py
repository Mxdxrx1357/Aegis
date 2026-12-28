from django.contrib import admin

from .models import Candle, CandleRevision, CorporateAction, Instrument


@admin.register(Instrument)
class InstrumentAdmin(admin.ModelAdmin):
    list_display = ("symbol", "exchange", "market", "quote_currency", "is_active")
    list_filter = ("market", "is_active")
    search_fields = ("symbol", "name", "exchange")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(CorporateAction)
class CorporateActionAdmin(admin.ModelAdmin):
    list_display = ("instrument", "action_type", "status", "ex_date", "amount", "ratio")
    list_filter = ("action_type", "status", "instrument__market")
    search_fields = ("instrument__symbol",)
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Candle)
class CandleAdmin(admin.ModelAdmin):
    list_display = (
        "instrument",
        "timeframe",
        "timestamp",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "revision",
    )
    list_filter = ("timeframe", "source", "instrument__market")
    search_fields = ("instrument__symbol",)
    readonly_fields = ("created_at", "updated_at")
    list_select_related = ("instrument",)


@admin.register(CandleRevision)
class CandleRevisionAdmin(admin.ModelAdmin):
    list_display = (
        "candle",
        "revision",
        "source",
        "close",
        "replaced_by_source",
        "replaced_at",
    )
    list_filter = ("source", "replaced_by_source")
    search_fields = ("candle__instrument__symbol",)
    readonly_fields = (
        "candle",
        "revision",
        "source",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "replaced_by_source",
        "replaced_at",
    )
    list_select_related = ("candle", "candle__instrument")
