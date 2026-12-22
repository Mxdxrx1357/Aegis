from django.urls import path

from .views import (
    WorkspaceAuditExportView,
    WorkspaceListCreateView,
    WorkspaceNotificationSettingsView,
)

app_name = "workspaces"

urlpatterns = [
    path("", WorkspaceListCreateView.as_view(), name="list-create"),
    path(
        "<uuid:workspace_id>/notifications/",
        WorkspaceNotificationSettingsView.as_view(),
        name="workspace-notifications",
    ),
    path(
        "<uuid:workspace_id>/audit/export/",
        WorkspaceAuditExportView.as_view(),
        name="workspace-audit-export",
    ),
]
