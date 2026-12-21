from django.urls import path

from .views import (
    PaperAccountControlView,
    PaperAccountDetailView,
    PaperAccountListCreateView,
    PaperControlView,
    PaperEquityHistoryView,
    PaperOrderCancelView,
    PaperOrderListCreateView,
    PaperPortfolioView,
    PaperStrategyLinkDetailView,
    PaperStrategyLinkListCreateView,
    PaperStrategyLinkPerformanceView,
)

app_name = "paper_trading"

urlpatterns = [
    path("control/", PaperControlView.as_view(), name="control"),
    path("portfolio/", PaperPortfolioView.as_view(), name="portfolio"),
    path("accounts/", PaperAccountListCreateView.as_view(), name="account-list-create"),
    path("accounts/<uuid:account_id>/", PaperAccountDetailView.as_view(), name="account-detail"),
    path(
        "accounts/<uuid:account_id>/control/",
        PaperAccountControlView.as_view(),
        name="account-control",
    ),
    path(
        "accounts/<uuid:account_id>/equity-history/",
        PaperEquityHistoryView.as_view(),
        name="account-equity-history",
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
