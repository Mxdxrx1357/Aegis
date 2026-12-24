from django.urls import path

from .extra_views import (
    BrokerIncidentActionView,
    BrokerIncidentListView,
    BrokerLiveApprovalView,
    BrokerReconciliationView,
    BrokerStreamView,
)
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
        "incidents/",
        BrokerIncidentListView.as_view(),
        name="incident-list",
    ),
    path(
        "incidents/<uuid:incident_id>/<str:action>/",
        BrokerIncidentActionView.as_view(),
        name="incident-action",
    ),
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
        "<uuid:connection_id>/stream/",
        BrokerStreamView.as_view(),
        name="connection-stream",
    ),
    path(
        "<uuid:connection_id>/live-approval/<str:action>/",
        BrokerLiveApprovalView.as_view(),
        name="live-approval",
    ),
    path(
        "<uuid:connection_id>/reconciliation/",
        BrokerReconciliationView.as_view(),
        name="reconciliation",
    ),
    path(
        "<uuid:connection_id>/incidents/",
        BrokerIncidentListView.as_view(),
        name="connection-incident-list",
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
