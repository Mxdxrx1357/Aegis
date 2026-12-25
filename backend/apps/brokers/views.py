"""Workspace-scoped API views for broker connections and live orders."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.markets.models import Instrument
from apps.workspaces.access import get_membership_or_404, require_write_role

from apps.strategies.models import StrategyVersion

from .models import BrokerConnection, BrokerOrder, BrokerStrategyLink
from .broker_ops import sync_broker_orders, update_broker_connection
from .serializers import (
    BrokerConnectionCreateSerializer,
    BrokerConnectionSerializer,
    BrokerConnectionUpdateSerializer,
    BrokerOrderCreateSerializer,
    BrokerOrderSerializer,
    BrokerStrategyLinkCreateSerializer,
    BrokerStrategyLinkSerializer,
    BrokerStrategyLinkUpdateSerializer,
)
from .services import (
    broker_account_snapshot,
    cancel_broker_order,
    create_broker_connection,
    create_broker_strategy_link,
    delete_broker_strategy_link,
    disable_broker_connection,
    place_broker_order,
    update_broker_strategy_link,
    verify_broker_connection,
)


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


def _get_connection_or_404(workspace_id, connection_id) -> BrokerConnection:
    connection = BrokerConnection.objects.filter(
        workspace_id=workspace_id, pk=connection_id
    ).first()
    if connection is None:
        raise NotFound("Broker connection not found.")
    return connection


class BrokerConnectionListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        connections = BrokerConnection.objects.filter(workspace_id=workspace_id).select_related("created_by")
        return Response(BrokerConnectionSerializer(connections, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = BrokerConnectionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            connection = create_broker_connection(
                workspace=membership.workspace,
                name=serializer.validated_data["name"],
                provider=serializer.validated_data["provider"],
                mode=serializer.validated_data.get("mode", BrokerConnection.MODE_PAPER),
                base_url=serializer.validated_data.get("base_url", ""),
                credentials=serializer.validated_data.get("credentials") or {},
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(
            BrokerConnectionSerializer(connection).data,
            status=status.HTTP_201_CREATED,
        )


class BrokerConnectionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        return Response(BrokerConnectionSerializer(connection).data)

    def patch(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        serializer = BrokerConnectionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            connection = update_broker_connection(
                connection, serializer.validated_data, actor=request.user
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerConnectionSerializer(connection).data)


class BrokerConnectionVerifyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        try:
            connection = verify_broker_connection(connection, actor=request.user)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerConnectionSerializer(connection).data)


class BrokerConnectionDisableView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        connection = disable_broker_connection(connection, actor=request.user)
        return Response(BrokerConnectionSerializer(connection).data)


class BrokerAccountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        try:
            snapshot = broker_account_snapshot(connection)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(snapshot)


class BrokerOrderListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        orders = connection.orders.all()
        return Response(BrokerOrderSerializer(orders, many=True).data)

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        serializer = BrokerOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instrument = None
        instrument_id = serializer.validated_data.get("instrument_id")
        if instrument_id:
            instrument = Instrument.objects.filter(pk=instrument_id).first()
            if instrument is None:
                raise DRFValidationError({"instrument_id": "Instrument not found."})
        symbol = serializer.validated_data.get("symbol") or (
            instrument.symbol if instrument else ""
        )
        if not symbol:
            raise DRFValidationError({"symbol": "Symbol or instrument_id is required."})
        try:
            order = place_broker_order(
                connection=connection,
                instrument=instrument,
                symbol=symbol,
                side=serializer.validated_data["side"],
                order_type=serializer.validated_data["order_type"],
                quantity=serializer.validated_data["quantity"],
                limit_price=serializer.validated_data.get("limit_price"),
                client_order_id=serializer.validated_data.get("client_order_id") or None,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        response_status = (
            status.HTTP_200_OK
            if getattr(order, "idempotent_replay", False)
            else status.HTTP_201_CREATED
        )
        return Response(BrokerOrderSerializer(order).data, status=response_status)


class BrokerOrderCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, connection_id, order_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        order = BrokerOrder.objects.filter(
            connection=connection, pk=order_id
        ).first()
        if order is None:
            raise NotFound("Broker order not found.")
        try:
            order = cancel_broker_order(order, actor=request.user)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerOrderSerializer(order).data)


class BrokerOrderSyncView(APIView):
    """Refresh open broker orders from the provider and store fills."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        stats = sync_broker_orders(connection, actor=request.user)
        return Response({"connection_id": str(connection.id), **stats})


class BrokerStrategyLinkListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        links = connection.strategy_links.select_related(
            "strategy_version__strategy", "instrument"
        )
        return Response(BrokerStrategyLinkSerializer(links, many=True).data)

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        serializer = BrokerStrategyLinkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        version = StrategyVersion.objects.filter(
            pk=data["strategy_version_id"], strategy__workspace_id=workspace_id
        ).first()
        if version is None:
            raise DRFValidationError(
                {"strategy_version_id": "Strategy version not found."}
            )
        instrument = Instrument.objects.filter(pk=data["instrument_id"]).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})
        try:
            link = create_broker_strategy_link(
                connection=connection,
                strategy_version=version,
                instrument=instrument,
                timeframe=data["timeframe"],
                quantity=data["quantity"],
                parameters=data.get("parameters") or {},
                max_order_value=data.get("max_order_value"),
                max_position_value=data.get("max_position_value"),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(
            BrokerStrategyLinkSerializer(link).data,
            status=status.HTTP_201_CREATED,
        )


class BrokerStrategyLinkDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_link_or_404(self, workspace_id, connection_id, link_id) -> BrokerStrategyLink:
        link = (
            BrokerStrategyLink.objects.select_related(
                "connection", "instrument", "strategy_version__strategy"
            )
            .filter(
                pk=link_id,
                connection_id=connection_id,
                connection__workspace_id=workspace_id,
            )
            .first()
        )
        if link is None:
            raise NotFound("Broker strategy link not found.")
        return link

    def patch(self, request, workspace_id, connection_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        link = self._get_link_or_404(workspace_id, connection_id, link_id)
        serializer = BrokerStrategyLinkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            link = update_broker_strategy_link(
                link, serializer.validated_data, actor=request.user
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerStrategyLinkSerializer(link).data)

    def delete(self, request, workspace_id, connection_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        link = self._get_link_or_404(workspace_id, connection_id, link_id)
        delete_broker_strategy_link(link, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
