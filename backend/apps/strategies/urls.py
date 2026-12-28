from django.urls import path

from .views import (
    StrategyCodeCheckView,
    StrategyDetailView,
    StrategyFromTemplateView,
    StrategyShareView,
    StrategyListCreateView,
    StrategyVersionDetailView,
    StrategyVersionDiffView,
    StrategyVersionRollbackView,
    StrategyVersionListCreateView,
    StrategyVersionParameterSchemaView,
    StrategyVersionLiveApprovalApproveView,
    StrategyVersionLiveApprovalRejectView,
    StrategyVersionLiveApprovalStreamView,
    StrategyVersionLiveApprovalRequestView,
    StrategyVersionRunView,
    StrategyVersionRunListView,
    StrategyVersionStateView,
)

app_name = "strategies"

urlpatterns = [
    path("", StrategyListCreateView.as_view(), name="list-create"),
    path(
        "from-template/",
        StrategyFromTemplateView.as_view(),
        name="from-template",
    ),
    path("check-code/", StrategyCodeCheckView.as_view(), name="check-code"),
    path(
        "<uuid:strategy_id>/share/",
        StrategyShareView.as_view(),
        name="share",
    ),
    path("<uuid:strategy_id>/", StrategyDetailView.as_view(), name="detail"),
    path(
        "<uuid:strategy_id>/versions/",
        StrategyVersionListCreateView.as_view(),
        name="version-list-create",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/",
        StrategyVersionDetailView.as_view(),
        name="version-detail",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/run/",
        StrategyVersionRunView.as_view(),
        name="version-run",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/runs/",
        StrategyVersionRunListView.as_view(),
        name="version-runs",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/state/",
        StrategyVersionStateView.as_view(),
        name="version-state",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/parameters/",
        StrategyVersionParameterSchemaView.as_view(),
        name="version-parameters",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/diff/",
        StrategyVersionDiffView.as_view(),
        name="version-diff",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/rollback/",
        StrategyVersionRollbackView.as_view(),
        name="version-rollback",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/live-approval/request/",
        StrategyVersionLiveApprovalRequestView.as_view(),
        name="version-live-approval-request",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/live-approval/approve/",
        StrategyVersionLiveApprovalApproveView.as_view(),
        name="version-live-approval-approve",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/live-approval/reject/",
        StrategyVersionLiveApprovalRejectView.as_view(),
        name="version-live-approval-reject",
    ),
    path(
        "<uuid:strategy_id>/versions/<uuid:version_id>/live-approval/stream/",
        StrategyVersionLiveApprovalStreamView.as_view(),
        name="version-live-approval-stream",
    ),
]
