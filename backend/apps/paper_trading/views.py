"""Workspace-scoped API views for paper trading.

Non-members get 404. Viewers can read accounts, positions and orders; owners,
admins and members can create accounts, place orders and cancel orders.
Prices come from the latest stored candle close on the server.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.markets.models import Instrument
from apps.workspaces.access import get_membership_or_404, require_write_role

from .models import PaperAccount, PaperOrder
from .serializers import (
    PaperAccountCreateSerializer,
    PaperAccountSerializer,
    PaperOrderCreateSerializer,
    PaperOrderSerializer,
)
from .services import account_snapshot, cancel_order, create_account, place_order


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


def _text(value) -> str:
    """Plain decimal text without scientific notation (for example 0.0000000000)."""
    return format(value, "f")


def _get_account_or_404(workspace_id, account_id) -> PaperAccount:
    account = PaperAccount.objects.filter(workspace_id=workspace_id, pk=account_id).first()
    if account is None:
        raise NotFound("Paper account not found.")
    return account


class PaperAccountListCreateView(APIView):
    """List paper accounts with their summary and create a new account."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        accounts = PaperAccount.objects.filter(workspace_id=workspace_id)
        data = []
        for account in accounts:
            snapshot = account_snapshot(account)
            item = PaperAccountSerializer(account).data
            item["cash"] = _text(snapshot["cash"])
            item["positions_value"] = _text(snapshot["positions_value"])
            item["equity"] = _text(snapshot["equity"])
            item["position_count"] = len(snapshot["positions"])
            data.append(item)
        return Response(data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = PaperAccountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            account = create_account(
                workspace=membership.workspace,
                name=data["name"],
                initial_cash=data["initial_cash"],
                base_currency=data.get("base_currency", "USD"),
                fee_rate=data["fee_rate"],
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        payload = PaperAccountSerializer(account).data
        payload["positions_value"] = "0.0000000000"
        payload["equity"] = _text(account.cash)
        payload["position_count"] = 0
        return Response(payload, status=status.HTTP_201_CREATED)


class PaperAccountDetailView(APIView):
    """Return one paper account with cash, positions and equity."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        snapshot = account_snapshot(account)
        payload = PaperAccountSerializer(account).data
        payload["cash"] = _text(snapshot["cash"])
        payload["positions_value"] = _text(snapshot["positions_value"])
        payload["equity"] = _text(snapshot["equity"])
        payload["positions"] = [
            {
                "instrument_id": str(item["instrument_id"]),
                "symbol": item["symbol"],
                "exchange": item["exchange"],
                "quantity": _text(item["quantity"]),
                "average_cost": _text(item["average_cost"]),
                "market_price": (
                    _text(item["market_price"]) if item["market_price"] is not None else None
                ),
                "market_value": (
                    _text(item["market_value"]) if item["market_value"] is not None else None
                ),
                "unrealized_pnl": (
                    _text(item["unrealized_pnl"]) if item["unrealized_pnl"] is not None else None
                ),
            }
            for item in snapshot["positions"]
        ]
        return Response(payload)


class PaperOrderListCreateView(APIView):
    """List a paper account's orders and place a new order."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        orders = account.orders.select_related("instrument").prefetch_related("fills")
        return Response(PaperOrderSerializer(orders, many=True).data)

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        instrument = Instrument.objects.filter(pk=data["instrument_id"]).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})
        try:
            order = place_order(
                account=account,
                instrument=instrument,
                side=data["side"],
                order_type=data.get("order_type", PaperOrder.OrderType.MARKET),
                quantity=data["quantity"],
                limit_price=data.get("limit_price"),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        order = (
            PaperOrder.objects.filter(pk=order.pk)
            .select_related("instrument")
            .prefetch_related("fills")
            .first()
        )
        return Response(PaperOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class PaperOrderCancelView(APIView):
    """Cancel a pending paper order."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id, order_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        order = account.orders.filter(pk=order_id).first()
        if order is None:
            raise NotFound("Paper order not found.")
        try:
            order = cancel_order(account=account, order=order)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(PaperOrderSerializer(order).data)
