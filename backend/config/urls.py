"""Root URL configuration for Project Aegis."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.workspaces.public_views import public_share_link
from apps.workspaces.views import (
    CommentDeleteView,
    CommentListCreateView,
    ShareLinkListCreateView,
    ShareLinkRevokeView,
    stripe_webhook,
    ApiTokenListCreateView,
    ApiTokenRevokeView,
    ApiTokenUpdateView,
    WorkspaceAlertAcknowledgeView,
    WorkspaceAlertAssignView,
    WorkspaceAlertDeliveryListView,
    WorkspaceAlertInboxView,
    WorkspaceAlertListView,
    WorkspaceAlertReadAllView,
    WorkspaceAlertReadView,
    WorkspaceAlertResolveView,
    WorkspaceAlertSnoozeView,
    WorkspaceAuditListView,
    WorkspaceNotificationSettingsView,
    WorkspaceNotificationTestView,
    WorkspaceScheduledJobAcknowledgeView,
    WorkspaceSystemHealthView,
)

from apps.strategies.views import RunnerHealthView, StrategyTemplateListView

from apps.observability.metrics import MetricsView

from .views import healthz, readyz, serve_frontend

urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("readyz/", readyz, name="readyz"),
    path("metrics/", MetricsView.as_view(), name="metrics"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path(
        "api/v1/public/reports/<str:token>/",
        public_share_link,
        name="public-share-link",
    ),
    path("api/v1/billing/webhook/", stripe_webhook, name="stripe-webhook"),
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
        "api/v1/workspaces/<uuid:workspace_id>/alerts/inbox/",
        WorkspaceAlertInboxView.as_view(),
        name="workspace-alert-inbox",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/read-all/",
        WorkspaceAlertReadAllView.as_view(),
        name="workspace-alert-read-all",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/alerts/<uuid:alert_id>/read/",
        WorkspaceAlertReadView.as_view(),
        name="workspace-alert-read",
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
        "api/v1/workspaces/<uuid:workspace_id>/comments/",
        CommentListCreateView.as_view(),
        name="workspace-comments",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/comments/<uuid:comment_id>/",
        CommentDeleteView.as_view(),
        name="workspace-comment-delete",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/share-links/",
        ShareLinkListCreateView.as_view(),
        name="workspace-share-links",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/share-links/<uuid:link_id>/",
        ShareLinkRevokeView.as_view(),
        name="workspace-share-link-revoke",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/system-health/",
        WorkspaceSystemHealthView.as_view(),
        name="workspace-system-health",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/scheduled-jobs/<str:job_name>/acknowledge/",
        WorkspaceScheduledJobAcknowledgeView.as_view(),
        name="workspace-scheduled-job-acknowledge",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/api-tokens/",
        ApiTokenListCreateView.as_view(),
        name="workspace-api-tokens",
    ),
    path(
        "api/v1/workspaces/<uuid:workspace_id>/api-tokens/<uuid:token_id>/",
        ApiTokenUpdateView.as_view(),
        name="workspace-api-token-update",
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
    path(
        "api/v1/workspaces/<uuid:workspace_id>/brokers/",
        include("apps.brokers.urls"),
    ),
    path("api/v1/instruments/", include("apps.markets.urls")),
    path("api/v1/strategy-templates/", StrategyTemplateListView.as_view(), name="strategy-templates"),
]

# Serve the statically exported desktop frontend when it is configured.
if settings.FRONTEND_DIR:
    urlpatterns += [re_path(r"^(?!api/|admin/|healthz/).*$", serve_frontend)]
