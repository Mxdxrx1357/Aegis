from django.urls import path

from .views import WorkspaceListCreateView, WorkspaceNotificationSettingsView

app_name = "workspaces"

urlpatterns = [
    path("", WorkspaceListCreateView.as_view(), name="list-create"),
    path(
        "<uuid:workspace_id>/notifications/",
        WorkspaceNotificationSettingsView.as_view(),
        name="workspace-notifications",
    ),
]
