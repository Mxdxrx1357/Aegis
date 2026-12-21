"""Root URL configuration for Project Aegis."""

from django.contrib import admin
from django.urls import include, path

from apps.workspaces.views import (
    WorkspaceAlertDeliveryListView,
    WorkspaceAlertListView,
    WorkspaceAlertResolveView,
    WorkspaceAuditListView,
    WorkspaceNotificationSettingsView,
    WorkspaceNotificationTestView,
)

from apps.strategies.views import RunnerHealthView

from .views import healthz

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/workspaces/", include("apps.workspaces.urls")),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/audit/",
        WorkspaceAuditListView.as_view(),
        name="workspace-audit",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/",
        WorkspaceAlertListView.as_view(),
        name="workspace-alerts",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/<uuid:alert_id>/resolve/",
        WorkspaceAlertResolveView.as_view(),
        name="workspace-alert-resolve",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/notifications/",
        WorkspaceNotificationSettingsView.as_view(),
        name="workspace-notifications",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/notifications/deliveries/",
        WorkspaceAlertDeliveryListView.as_view(),
        name="workspace-notification-deliveries",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/notifications/test/",
        WorkspaceNotificationTestView.as_view(),
        name="workspace-notification-test",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/strategies/",
        include("apps.strategies.urls"),
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/runner-health/",
        RunnerHealthView.as_view(),
        name="runner-health",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/backtests/",
        include("apps.backtesting.urls"),
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/paper/",
        include("apps.paper_trading.urls"),
    ),
    path("api/v1/instruments/", include("apps.markets.urls")),
]
