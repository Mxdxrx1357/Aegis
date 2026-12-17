from django.urls import path

from .views import (
    StrategyDetailView,
    StrategyListCreateView,
    StrategyVersionDetailView,
    StrategyVersionListCreateView,
    StrategyVersionRunView,
)

app_name = "strategies"

urlpatterns = [
    path("", StrategyListCreateView.as_view(), name="list-create"),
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
]
