from django.urls import path

from .views import (
    PaperAccountArchiveView,
    PaperAccountCashAdjustmentView,
    PaperAccountCloneView,
    PaperAccountControlView,
    PaperAccountDetailView,
    PaperAccountTaxLotsExportView,
    PaperAccountTaxLotsView,
    PaperAccountReconciliationView,
    PaperAccountRiskView,
    PaperAccountListCreateView,
    PaperAccountResetView,
    PaperAccountStreamView,
    PaperBulkControlView,
    PaperControlView,
    PaperEquityHistoryView,
    PaperIncidentTimelineView,
    PaperOrderCancelView,
    PaperOrderListCreateView,
    PaperPortfolioOptimizeView,
    PaperPortfolioSimulationView,
    PaperWorkspaceRiskView,
    PaperPortfolioView,
    PaperStrategyLinkDetailView,
    PaperStrategyLinkListCreateView,
    PaperStrategyLinkPerformanceView,
)

app_name = "paper_trading"

urlpatterns = [
    path("control/", PaperControlView.as_view(), name="control"),
    path("bulk-control/", PaperBulkControlView.as_view(), name="bulk-control"),
    path("incidents/", PaperIncidentTimelineView.as_view(), name="incidents"),
    path("portfolio/", PaperPortfolioView.as_view(), name="portfolio"),
    path(
        "portfolio/simulate/",
        PaperPortfolioSimulationView.as_view(),
        name="portfolio-simulate",
    ),
    path(
        "portfolio/optimize/",
        PaperPortfolioOptimizeView.as_view(),
        name="portfolio-optimize",
    ),
    path(
        "portfolio/risk/",
        PaperWorkspaceRiskView.as_view(),
        name="portfolio-risk",
    ),
    path("accounts/", PaperAccountListCreateView.as_view(), name="account-list-create"),
    path("accounts/<uuid:account_id>/", PaperAccountDetailView.as_view(), name="account-detail"),
    path(
        "accounts/<uuid:account_id>/control/",
        PaperAccountControlView.as_view(),
        name="account-control",
    ),
    path(
        "accounts/<uuid:account_id>/reset/",
        PaperAccountResetView.as_view(),
        name="account-reset",
    ),
    path(
        "accounts/<uuid:account_id>/clone/",
        PaperAccountCloneView.as_view(),
        name="account-clone",
    ),
    path(
        "accounts/<uuid:account_id>/archive/",
        PaperAccountArchiveView.as_view(),
        name="account-archive",
    ),
    path(
        "accounts/<uuid:account_id>/cash-adjustment/",
        PaperAccountCashAdjustmentView.as_view(),
        name="account-cash-adjustment",
    ),
    path(
        "accounts/<uuid:account_id>/equity-history/",
        PaperEquityHistoryView.as_view(),
        name="account-equity-history",
    ),
    path(
        "accounts/<uuid:account_id>/stream/",
        PaperAccountStreamView.as_view(),
        name="account-stream",
    ),
    path(
        "accounts/<uuid:account_id>/tax-lots/",
        PaperAccountTaxLotsView.as_view(),
        name="account-tax-lots",
    ),
    path(
        "accounts/<uuid:account_id>/tax-lots/export/",
        PaperAccountTaxLotsExportView.as_view(),
        name="account-tax-lots-export",
    ),
    path(
        "accounts/<uuid:account_id>/risk/",
        PaperAccountRiskView.as_view(),
        name="account-risk",
    ),
    path(
        "accounts/<uuid:account_id>/reconciliation/",
        PaperAccountReconciliationView.as_view(),
        name="account-reconciliation",
    ),
    path(
        "accounts/<uuid:account_id>/orders/",
        PaperOrderListCreateView.as_view(),
        name="order-list-create",
    ),
    path(
        "accounts/<uuid:account_id>/orders/<uuid:order_id>/cancel/",
        PaperOrderCancelView.as_view(),
        name="order-cancel",
    ),
    path(
        "accounts/<uuid:account_id>/strategies/",
        PaperStrategyLinkListCreateView.as_view(),
        name="strategy-link-list-create",
    ),
    path(
        "accounts/<uuid:account_id>/strategies/<uuid:link_id>/",
        PaperStrategyLinkDetailView.as_view(),
        name="strategy-link-detail",
    ),
    path(
        "accounts/<uuid:account_id>/strategies/<uuid:link_id>/performance/",
        PaperStrategyLinkPerformanceView.as_view(),
        name="strategy-link-performance",
    ),
]
