from django.urls import path

from .views import CandleListView, InstrumentDetailView, InstrumentListView

app_name = "markets"

urlpatterns = [
    path("", InstrumentListView.as_view(), name="instrument-list"),
    path("<uuid:pk>/", InstrumentDetailView.as_view(), name="instrument-detail"),
    path("<uuid:pk>/candles/", CandleListView.as_view(), name="candle-list"),
]
