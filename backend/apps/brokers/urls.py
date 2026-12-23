from django.urls import path

from .views import (
    BrokerAccountView,
    BrokerConnectionDetailView,
    BrokerConnectionDisableView,
    BrokerConnectionListCreateView,
    BrokerConnectionVerifyView,
    BrokerOrderCancelView,
    BrokerOrderListCreateView,
    BrokerStrategyLinkDetailView,
    BrokerStrategyLinkListCreateView,
)

app_name = "brokers"

urlpatterns = [
    path("", BrokerConnectionListCreateView.as_view(), name="connection-list-create"),
    path(
        "<uuid:connection_id>/",
        BrokerConnectionDetailView.as_view(),
        name="connection-detail",
    ),
    path(
        "<uuid:connection_id>/verify/",
        BrokerConnectionVerifyView.as_view(),
        name="connection-verify",
    ),
    path(
        "<uuid:connection_id>/disable/",
        BrokerConnectionDisableView.as_view(),
        name="connection-disable",
    ),
    path(
        "<uuid:connection_id>/account/",
        BrokerAccountView.as_view(),
        name="connection-account",
    ),
    path(
        "<uuid:connection_id>/orders/",
        BrokerOrderListCreateView.as_view(),
        name="order-list-create",
    ),
    path(
        "<uuid:connection_id>/orders/<uuid:order_id>/cancel/",
        BrokerOrderCancelView.as_view(),
        name="order-cancel",
    ),
    path(
        "<uuid:connection_id>/strategies/",
        BrokerStrategyLinkListCreateView.as_view(),
        name="strategy-link-list-create",
    ),
    path(
        "<uuid:connection_id>/strategies/<uuid:link_id>/",
        BrokerStrategyLinkDetailView.as_view(),
        name="strategy-link-detail",
    ),
]
