from django.urls import path

from .views import (
    CandleListView,
    CandleQualityView,
    CorporateActionListView,
    InstrumentDetailView,
    InstrumentListView,
    MarketQualityIncidentListView,
    MarketQualityView,
)

app_name = "markets"

urlpatterns = [
    path("", InstrumentListView.as_view(), name="instrument-list"),
    path("quality/", MarketQualityView.as_view(), name="market-quality"),
    path(
        "quality/incidents/",
        MarketQualityIncidentListView.as_view(),
        name="market-quality-incidents",
    ),
    path("<uuid:pk>/", InstrumentDetailView.as_view(), name="instrument-detail"),
    path("<uuid:pk>/candles/", CandleListView.as_view(), name="candle-list"),
    path(
        "<uuid:pk>/corporate-actions/",
        CorporateActionListView.as_view(),
        name="corporate-action-list",
    ),
    path("<uuid:pk>/quality/", CandleQualityView.as_view(), name="candle-quality"),
]
