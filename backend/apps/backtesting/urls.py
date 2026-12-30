from django.urls import path

from .views import (
    BacktestBatchDetailView,
    BacktestCandleRangeView,
    BacktestCompareView,
    BacktestDataQualityView,
    BacktestDetailView,
    BacktestReplayView,
    BacktestListCreateView,
    BacktestSweepListCreateView,
    BacktestTradesExportView,
    BacktestVerifyView,
    ExperimentAttachView,
    ExperimentDetailView,
    ExperimentExportView,
    ExperimentListCreateView,
    ExperimentPreRegisterView,
    ExperimentVerificationListView,
    ExperimentVerifyView,
    PortfolioBacktestDetailView,
    PortfolioBacktestListCreateView,
)

app_name = "backtesting"

urlpatterns = [
    path("", BacktestListCreateView.as_view(), name="list-create"),
    path("compare/", BacktestCompareView.as_view(), name="compare"),
    path("data-quality/", BacktestDataQualityView.as_view(), name="data-quality"),
    path(
        "candle-range/",
        BacktestCandleRangeView.as_view(),
        name="candle-range",
    ),
    path("sweeps/", BacktestSweepListCreateView.as_view(), name="sweeps"),
    path("sweeps/<uuid:batch_id>/", BacktestBatchDetailView.as_view(), name="batch-detail"),
    path("experiments/", ExperimentListCreateView.as_view(), name="experiments"),
    path(
        "experiments/<uuid:experiment_id>/",
        ExperimentDetailView.as_view(),
        name="experiment-detail",
    ),
    path(
        "experiments/pre-register/",
        ExperimentPreRegisterView.as_view(),
        name="experiment-pre-register",
    ),
    path(
        "experiments/<uuid:experiment_id>/attach/",
        ExperimentAttachView.as_view(),
        name="experiment-attach",
    ),
    path(
        "experiments/<uuid:experiment_id>/export/",
        ExperimentExportView.as_view(),
        name="experiment-export",
    ),
    path(
        "experiments/<uuid:experiment_id>/verifications/",
        ExperimentVerificationListView.as_view(),
        name="experiment-verifications",
    ),
    path(
        "experiments/<uuid:experiment_id>/verify/",
        ExperimentVerifyView.as_view(),
        name="experiment-verify",
    ),
    path("portfolio/", PortfolioBacktestListCreateView.as_view(), name="portfolio"),
    path(
        "portfolio/<uuid:portfolio_id>/",
        PortfolioBacktestDetailView.as_view(),
        name="portfolio-detail",
    ),
    path("<uuid:run_id>/", BacktestDetailView.as_view(), name="detail"),
    path(
        "<uuid:run_id>/trades.csv/",
        BacktestTradesExportView.as_view(),
        name="trades-export",
    ),
    path(
        "<uuid:run_id>/replay/",
        BacktestReplayView.as_view(),
        name="replay",
    ),
    path(
        "<uuid:run_id>/verify/",
        BacktestVerifyView.as_view(),
        name="verify",
    ),
]
