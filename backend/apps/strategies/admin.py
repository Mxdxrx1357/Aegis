from django.contrib import admin

from .models import SandboxRunRecord, Strategy, StrategyState, StrategyVersion


class StrategyVersionInline(admin.TabularInline):
    model = StrategyVersion
    extra = 0
    can_delete = False
    readonly_fields = ("id", "version", "code", "parameters", "created_by", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Strategy)
class StrategyAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "created_by", "created_at")
    search_fields = ("name", "workspace__name")
    list_select_related = ("workspace", "created_by")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = (StrategyVersionInline,)


@admin.register(StrategyVersion)
class StrategyVersionAdmin(admin.ModelAdmin):
    list_display = ("strategy", "version", "created_by", "created_at")
    list_select_related = ("strategy", "strategy__workspace", "created_by")
    readonly_fields = (
        "id",
        "strategy",
        "version",
        "code",
        "parameters",
        "created_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # Version rows are immutable.
        return False


@admin.register(SandboxRunRecord)
class SandboxRunRecordAdmin(admin.ModelAdmin):
    list_display = (
        "started_at",
        "workspace",
        "strategy_version",
        "trigger",
        "status",
        "finished_at",
        "error",
    )
    list_filter = ("status", "trigger")
    search_fields = ("error", "workspace__name")
    list_select_related = ("workspace", "strategy_version__strategy")
    readonly_fields = ("id", "started_at", "finished_at", "created_at")


@admin.register(StrategyState)
class StrategyStateAdmin(admin.ModelAdmin):
    list_display = ("strategy_version", "revision", "updated_at")
    list_select_related = ("strategy_version__strategy",)
    readonly_fields = ("strategy_version", "data", "revision", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        # State is reset through the API so the reset is audited.
        return False
