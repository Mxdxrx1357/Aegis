from django.urls import path

from .views import BacktestDetailView, BacktestListCreateView

app_name = "backtesting"

urlpatterns = [
    path("", BacktestListCreateView.as_view(), name="list-create"),
    path("<uuid:run_id>/", BacktestDetailView.as_view(), name="detail"),
]
