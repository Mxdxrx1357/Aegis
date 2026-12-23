"""Root URL configuration for Project Aegis."""

from django.contrib import admin
import os
from pathlib import Path

from django.urls import include, path, re_path
from django.http import FileResponse, Http404

from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.workspaces.views import (
    ApiTokenListCreateView,
    ApiTokenRevokeView,
    WorkspaceAlertAcknowledgeView,
    WorkspaceAlertAssignView,
    WorkspaceAlertDeliveryListView,
    WorkspaceAlertListView,
    WorkspaceAlertResolveView,
    WorkspaceAlertSnoozeView,
    WorkspaceAuditListView,
    WorkspaceNotificationSettingsView,
    WorkspaceNotificationTestView,
    WorkspaceSystemHealthView,
)

from apps.strategies.views import RunnerHealthView

from .views import healthz

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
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
        "api/v1/workspaces/<uuid:workspace_id>/alerts/<uuid:alert_id>/acknowledge/",
        WorkspaceAlertAcknowledgeView.as_view(),
        name="workspace-alert-acknowledge",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/<uuid:alert_id>/snooze/",
        WorkspaceAlertSnoozeView.as_view(),
        name="workspace-alert-snooze",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/<uuid:alert_id>/assign/",
        WorkspaceAlertAssignView.as_view(),
        name="workspace-alert-assign",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/system-health/",
        WorkspaceSystemHealthView.as_view(),
        name="workspace-system-health",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/api-tokens/",
        ApiTokenListCreateView.as_view(),
        name="workspace-api-tokens",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/api-tokens/<uuid:token_id>/revoke/",
        ApiTokenRevokeView.as_view(),
        name="workspace-api-token-revoke",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/reports/",
        include("apps.reporting.urls"),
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

# Serve a statically exported frontend when AEGIS_FRONTEND_DIR is set (desktop build).
_frontend_dir = os.environ.get("AEGIS_FRONTEND_DIR", "").strip()
if _frontend_dir:
    _frontend_path = Path(_frontend_dir).resolve()

    def _serve_frontend(request, path=""):
        if path:
            target = (_frontend_path / path).resolve()
            if _frontend_path in target.parents and target.is_file():
                return FileResponse(open(target, "rb"))
        index = _frontend_path / "index.html"
        if index.is_file():
            return FileResponse(open(index, "rb"))
        raise Http404

    urlpatterns += [re_path(r"^(?!api/|admin/|static/|healthz/|api/schema/|api/docs/).*$", _serve_frontend)]
