from django.contrib import admin

from .models import Strategy, StrategyVersion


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
