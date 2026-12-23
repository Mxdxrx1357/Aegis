"""Workspace-scoped API views for broker connections and live orders."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.markets.models import Instrument
from apps.workspaces.access import get_membership_or_404, require_write_role

from .models import BrokerConnection, BrokerOrder
from .serializers import (
    BrokerConnectionCreateSerializer,
    BrokerConnectionSerializer,
    BrokerOrderCreateSerializer,
    BrokerOrderSerializer,
)
from .services import (
    broker_account_snapshot,
    cancel_broker_order,
    create_broker_connection,
    disable_broker_connection,
    place_broker_order,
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
        connections = BrokerConnection.objects.filter(workspace_id=workspace_id)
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
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerOrderSerializer(order).data, status=status.HTTP_201_CREATED)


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
