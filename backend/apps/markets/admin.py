from django.contrib import admin

from .models import Candle, CorporateAction, Instrument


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
    list_display = ("instrument", "timeframe", "timestamp", "open", "high", "low", "close", "volume")
    list_filter = ("timeframe", "instrument__market")
    search_fields = ("instrument__symbol",)
    readonly_fields = ("created_at", "updated_at")
    list_select_related = ("instrument",)
