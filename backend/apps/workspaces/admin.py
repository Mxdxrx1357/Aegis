from django.contrib import admin

from .models import (
    Alert,
    AlertDelivery,
    AuditLog,
    Membership,
    Workspace,
    WorkspaceNotificationSettings,
    WorkspacePortfolioLimits,
)


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    readonly_fields = ("created_at", "updated_at")


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "created_by", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = (MembershipInline,)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("workspace", "user", "role", "created_at")
    list_filter = ("role",)
    search_fields = ("workspace__name", "user__email")
    list_select_related = ("workspace", "user")
    readonly_fields = ("created_at", "updated_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "workspace", "actor", "action", "target_type", "target_id")
    list_filter = ("action",)
    search_fields = ("action", "target_id", "actor__email")
    list_select_related = ("workspace", "actor")
    readonly_fields = (
        "created_at",
        "sequence",
        "previous_hash",
        "entry_hash",
    )

    def has_change_permission(self, request, obj=None):
        # Audit rows are append-only.
        return False


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("created_at", "workspace", "kind", "summary", "is_resolved")
    list_filter = ("kind", "is_resolved")
    search_fields = ("summary", "detail", "source_id")
    list_select_related = ("workspace",)
    readonly_fields = ("id", "created_at", "updated_at", "resolved_at")


@admin.register(AlertDelivery)
class AlertDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "alert",
        "channel",
        "event",
        "recipient",
        "status",
        "attempt_count",
        "next_attempt_at",
    )
    list_filter = ("channel", "event", "status")
    search_fields = ("recipient", "error")
    list_select_related = ("alert", "alert__workspace")
    readonly_fields = ("id", "created_at", "updated_at", "sent_at")


@admin.register(WorkspaceNotificationSettings)
class WorkspaceNotificationSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "workspace",
        "email_enabled",
        "webhook_url",
        "quiet_hours_start",
        "quiet_hours_end",
        "email_min_severity",
        "webhook_min_severity",
        "updated_at",
    )
    list_select_related = ("workspace",)


@admin.register(WorkspacePortfolioLimits)
class WorkspacePortfolioLimitsAdmin(admin.ModelAdmin):
    list_display = (
        "workspace",
        "max_gross_exposure",
        "max_net_exposure",
        "max_instrument_exposure",
        "max_account_exposure",
        "max_link_exposure",
        "max_daily_loss",
    )
    list_select_related = ("workspace",)
