from django.urls import path

from .views import (
    WorkspaceAuditExportView,
    WorkspaceListCreateView,
    WorkspaceNotificationSettingsView,
    WorkspaceSSOSettingsView,
    WorkspaceUsageView,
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
    path(
        "<uuid:workspace_id>/usage/",
        WorkspaceUsageView.as_view(),
        name="workspace-usage",
    ),
    path(
        "<uuid:workspace_id>/sso/",
        WorkspaceSSOSettingsView.as_view(),
        name="workspace-sso",
    ),
]
