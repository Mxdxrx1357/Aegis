from django.urls import path

from .views import (
    CandleListView,
    CandleQualityView,
    InstrumentDetailView,
    InstrumentListView,
    MarketQualityView,
)

app_name = "markets"

urlpatterns = [
    path("", InstrumentListView.as_view(), name="instrument-list"),
    path("quality/", MarketQualityView.as_view(), name="market-quality"),
    path("<uuid:pk>/", InstrumentDetailView.as_view(), name="instrument-detail"),
    path("<uuid:pk>/candles/", CandleListView.as_view(), name="candle-list"),
    path("<uuid:pk>/quality/", CandleQualityView.as_view(), name="candle-quality"),
]
