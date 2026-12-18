from django.urls import path

from .views import (
    BacktestDetailView,
    BacktestListCreateView,
    BacktestTradesExportView,
)

app_name = "backtesting"

urlpatterns = [
    path("", BacktestListCreateView.as_view(), name="list-create"),
    path("<uuid:run_id>/", BacktestDetailView.as_view(), name="detail"),
    path(
        "<uuid:run_id>/trades.csv/",
        BacktestTradesExportView.as_view(),
        name="trades-export",
    ),
]
