from django.contrib import admin

from .models import QueuedEmail


@admin.register(QueuedEmail)
class QueuedEmailAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "kind",
        "subject",
        "status",
        "attempt_count",
        "next_attempt_at",
        "sent_at",
    )
    list_filter = ("kind", "status")
    search_fields = ("subject", "recipients", "last_error")
    readonly_fields = ("id", "created_at", "updated_at", "sent_at", "last_attempt_at")
