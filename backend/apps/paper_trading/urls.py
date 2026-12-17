from django.urls import path

from .views import (
    PaperAccountDetailView,
    PaperAccountListCreateView,
    PaperOrderCancelView,
    PaperOrderListCreateView,
)

app_name = "paper_trading"

urlpatterns = [
    path("accounts/", PaperAccountListCreateView.as_view(), name="account-list-create"),
    path("accounts/<uuid:account_id>/", PaperAccountDetailView.as_view(), name="account-detail"),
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
]
