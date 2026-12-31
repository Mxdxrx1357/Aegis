"""Workspace-scoped API views for paper trading.

Non-members get 404. Viewers can read accounts, positions and orders; owners,
admins and members can create accounts, place orders and cancel orders.
Prices come from the latest stored candle close on the server.
"""

import csv
import uuid

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.markets.models import Instrument
from apps.strategies.models import StrategyVersion
from apps.workspaces.access import get_membership_or_404, require_write_role
from apps.workspaces.services import update_portfolio_limits

from .models import (
    PaperAccount,
    PaperLedgerEntry,
    PaperOrder,
    PaperExecutionAnomaly,
    PaperRiskDecision,
    PaperStrategyLink,
    PaperTradingControl,
)
from .operations_status import paper_operations_status
from .performance import link_performance, performance_attribution
from .serializers import (
    PaperAccountArchiveSerializer,
    PaperAccountCashAdjustmentSerializer,
    PaperAccountCloneSerializer,
    PaperAccountControlSerializer,
    PaperAccountCreateSerializer,
    PaperAccountRiskLimitsSerializer,
    PaperAccountSerializer,
    PaperBulkControlSerializer,
    PaperControlSerializer,
    PaperLedgerEntrySerializer,
    PaperOrderCreateSerializer,
    PaperExecutionAnomalySerializer,
    PaperRiskDecisionSerializer,
    PaperOrderSerializer,
    PaperStrategyLinkCreateSerializer,
    PaperStrategyLinkSerializer,
    PaperStrategyLinkUpdateSerializer,
    PortfolioLimitsUpdateSerializer,
    PortfolioOptimizationSerializer,
    RebalanceSimulationSerializer,
)
from .services import (
    _UNSET,
    account_drawdown,
    account_snapshot,
    account_tax_lots,
    adjust_account_cash,
    bulk_paper_control,
    cancel_order,
    clone_account,
    create_account,
    create_strategy_link,
    delete_strategy_link,
    paper_incident_timeline,
    place_order,
        portfolio_risk_summary,
    reconcile_paper_account,
    workspace_portfolio_risk,
    portfolio_snapshot,
    reset_account,
    optimize_rebalance,
    simulate_rebalance,
    set_account_archived,
    set_account_trading_paused,
    set_auto_trading_paused,
    update_account_risk_limits,
    update_strategy_link,
)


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


def _account_detail_payload(account: PaperAccount) -> dict:
    snapshot = account_snapshot(account)
    drawdown = account_drawdown(account)
    payload = PaperAccountSerializer(account).data
    payload["cash"] = _text(snapshot["cash"])
    payload["positions_value"] = _text(snapshot["positions_value"])
    payload["equity"] = _text(snapshot["equity"])
    payload["peak_equity"] = _text(drawdown["peak_equity"])
    payload["drawdown_pct"] = float(drawdown["drawdown_pct"])
    payload["drawdown_limit_reached"] = drawdown["limit_reached"]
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
    return payload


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
                slippage_bps=data.get("slippage_bps", "0"),
                spread_bps=data.get("spread_bps", "0"),
                fill_delay_seconds=data.get("fill_delay_seconds", 0),
                volume_limit_pct=data.get("volume_limit_pct", "0"),
                max_order_value=data.get("max_order_value"),
                max_position_value=data.get("max_position_value"),
                daily_loss_limit=data.get("daily_loss_limit"),
                max_drawdown_pct=data.get("max_drawdown_pct"),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        payload = PaperAccountSerializer(account).data
        payload["positions_value"] = "0.0000000000"
        payload["equity"] = _text(account.cash)
        payload["position_count"] = 0
        return Response(payload, status=status.HTTP_201_CREATED)


class PaperAccountStreamView(APIView):
    """Server-sent events with live equity and intraday P&L for one account."""

    permission_classes = [IsAuthenticated]

    # EventSource sends "Accept: text/event-stream", which the default JSON
    # and browsable renderers reject with 406. The response is a Django
    # StreamingHttpResponse, so skip DRF content negotiation.
    def perform_content_negotiation(self, request, force=False):
        from rest_framework.renderers import JSONRenderer

        return JSONRenderer(), "application/json"

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        from .stream import paper_account_stream_events

        try:
            max_events = int(request.query_params.get("max_events", "0"))
        except (TypeError, ValueError):
            max_events = 0
        max_events = max(0, min(max_events, 100))
        response = StreamingHttpResponse(
            paper_account_stream_events(account, max_events=max_events),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        # Tell proxies (including the Next.js frontend proxy) not to gzip the
        # stream: compression buffers chunks, so EventSource sees no events.
        response["Content-Encoding"] = "identity"
        return response


class PaperAccountDetailView(APIView):
    """Return one paper account with cash, positions and equity."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        return Response(_account_detail_payload(account))

    def patch(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperAccountRiskLimitsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        execution = {
            key: data.pop(key)
            for key in ("spread_bps", "fill_delay_seconds", "volume_limit_pct")
            if key in data
        }
        try:
            account = update_account_risk_limits(
                account=account,
                limits=data,
                execution=execution,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(_account_detail_payload(account))


class PaperAccountRiskView(APIView):
    """Return a VaR and price-shock stress summary for one paper account."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        try:
            confidence = Decimal(str(request.query_params.get("confidence", "0.95")))
            shock_pct = Decimal(str(request.query_params.get("shock_pct", "-0.10")))
        except Exception as exc:  # noqa: BLE001
            raise DRFValidationError(
                {"detail": "confidence and shock_pct must be decimal numbers."}
            ) from exc
        if not (Decimal("0") < confidence < Decimal("1")):
            raise DRFValidationError({"confidence": "Confidence must be between 0 and 1."})
        return Response(
            portfolio_risk_summary(
                account, confidence=confidence, shock_pct=shock_pct
            )
        )


class PaperWorkspaceRiskView(APIView):
    """Aggregate VaR and stress results across a workspace's paper accounts."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        from apps.workspaces.models import Workspace

        workspace = Workspace.objects.filter(pk=workspace_id).first()
        if workspace is None:
            raise NotFound("Workspace not found.")
        try:
            confidence = Decimal(str(request.query_params.get("confidence", "0.95")))
            shock_pct = Decimal(str(request.query_params.get("shock_pct", "-0.10")))
        except Exception as exc:  # noqa: BLE001
            raise DRFValidationError(
                {"detail": "confidence and shock_pct must be decimal numbers."}
            ) from exc
        if not (Decimal("0") < confidence < Decimal("1")):
            raise DRFValidationError({"confidence": "Confidence must be between 0 and 1."})

        return Response(
            workspace_portfolio_risk(
                workspace, confidence=confidence, shock_pct=shock_pct
            )
        )


class PaperAccountTaxLotsView(APIView):
    """Return FIFO tax lots and realized gains for one paper account."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        return Response(account_tax_lots(account))


class PaperAccountTaxLotsExportView(APIView):
    """Download FIFO tax lots and realized gains as CSV."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        payload = account_tax_lots(account)
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="tax-lots-{account.id}.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(
            [
                "type",
                "symbol",
                "quantity",
                "cost_price",
                "proceeds_price",
                "realized_pnl",
                "opened_at",
                "closed_at",
            ]
        )
        for lot in payload.get("open_lots", []):
            writer.writerow(
                [
                    "open",
                    lot.get("symbol", ""),
                    lot.get("quantity", ""),
                    lot.get("cost_price", ""),
                    "",
                    "",
                    lot.get("opened_at", ""),
                    "",
                ]
            )
        for lot in payload.get("closed_lots", []):
            writer.writerow(
                [
                    "closed",
                    lot.get("symbol", ""),
                    lot.get("quantity", ""),
                    lot.get("cost_price", ""),
                    lot.get("proceeds_price", ""),
                    lot.get("realized_pnl", ""),
                    lot.get("opened_at", ""),
                    lot.get("closed_at", ""),
                ]
            )
        return response


class PaperAccountResetView(APIView):
    """Clear account trading history and restore starting cash."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        account = reset_account(account=account, actor=request.user)
        return Response(_account_detail_payload(account))


class PaperAccountCloneView(APIView):
    """Clone account settings into a new empty account."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperAccountCloneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            cloned = clone_account(
                account=account,
                name=serializer.validated_data.get("name") or None,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(_account_detail_payload(cloned), status=status.HTTP_201_CREATED)


class PaperAccountArchiveView(APIView):
    """Archive or restore a paper account."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperAccountArchiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = set_account_archived(
            account=account,
            archived=serializer.validated_data["archived"],
            actor=request.user,
        )
        return Response(_account_detail_payload(account))


class PaperAccountCashAdjustmentView(APIView):
    """Add or remove cash with a required reason."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperAccountCashAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            account = adjust_account_cash(
                account=account,
                amount=serializer.validated_data["amount"],
                reason=serializer.validated_data["reason"],
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(_account_detail_payload(account))


class PaperBulkControlView(APIView):
    """Pause or resume many paper accounts or strategy links."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = PaperBulkControlSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = bulk_paper_control(
                workspace=membership.workspace,
                action=data["action"],
                scope=data.get("scope", "accounts"),
                account_ids=data.get("account_ids"),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(result)


class PaperOperationsStatusView(APIView):
    """Return read-only health of autonomous paper operation for the workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(paper_operations_status(membership.workspace))


class PaperIncidentTimelineView(APIView):
    """Return alerts and audit events for paper account incidents."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        account_id = request.query_params.get("account_id") or None
        link_id = request.query_params.get("link_id") or None
        return Response(
            paper_incident_timeline(
                workspace=membership.workspace,
                account_id=account_id,
                link_id=link_id,
                limit=int(request.query_params.get("limit", "100") or 100),
            )
        )


class PaperRiskDecisionListView(APIView):
    """List recorded paper risk-limit decisions for the workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = PaperRiskDecision.objects.filter(
            account__workspace=membership.workspace
        )
        for param, field in (("account_id", "account_id"), ("link_id", "source_link_id")):
            raw = request.query_params.get(param)
            if not raw:
                continue
            try:
                value = uuid.UUID(str(raw))
            except ValueError as exc:
                raise DRFValidationError(
                    {param: f"{param} must be a valid UUID."}
                ) from exc
            queryset = queryset.filter(**{field: value})
        outcome = request.query_params.get("outcome")
        if outcome:
            if outcome not in PaperRiskDecision.Outcome.values:
                raise DRFValidationError(
                    {"outcome": "outcome must be 'allowed' or 'blocked'."}
                )
            queryset = queryset.filter(outcome=outcome)
        stage = request.query_params.get("stage")
        if stage:
            if stage not in PaperRiskDecision.Stage.values:
                raise DRFValidationError(
                    {"stage": "stage must be 'placement' or 'fill'."}
                )
            queryset = queryset.filter(stage=stage)
        raw_limit = request.query_params.get("limit", "100") or "100"
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise DRFValidationError({"limit": "limit must be a whole number."}) from exc
        limit = max(1, min(limit, 500))
        return Response(PaperRiskDecisionSerializer(queryset[:limit], many=True).data)


class PaperExecutionAnomalyListView(APIView):
    """List recorded paper execution anomalies for the workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = PaperExecutionAnomaly.objects.filter(
            account__workspace=membership.workspace
        )
        for param, field in (("account_id", "account_id"), ("link_id", "source_link_id")):
            raw = request.query_params.get(param)
            if not raw:
                continue
            try:
                value = uuid.UUID(str(raw))
            except ValueError as exc:
                raise DRFValidationError(
                    {param: f"{param} must be a valid UUID."}
                ) from exc
            queryset = queryset.filter(**{field: value})
        code = request.query_params.get("code")
        if code:
            if code not in PaperExecutionAnomaly.Code.values:
                raise DRFValidationError(
                    {"code": "code is not a recognised execution anomaly code."}
                )
            queryset = queryset.filter(code=code)
        raw_limit = request.query_params.get("limit", "100") or "100"
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise DRFValidationError({"limit": "limit must be a whole number."}) from exc
        limit = max(1, min(limit, 500))
        return Response(PaperExecutionAnomalySerializer(queryset[:limit], many=True).data)


class PaperAccountControlView(APIView):
    """Read or set the kill switch and safety pause for one paper account."""

    permission_classes = [IsAuthenticated]

    def _payload(self, account: PaperAccount) -> dict:
        return {
            "trading_paused": account.trading_paused,
            "paused_at": account.paused_at.isoformat() if account.paused_at else None,
            "auto_paused": account.auto_paused,
            "auto_pause_reason": account.auto_pause_reason,
            "auto_paused_at": (
                account.auto_paused_at.isoformat() if account.auto_paused_at else None
            ),
        }

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        return Response(self._payload(account))

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperAccountControlSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = set_account_trading_paused(
            account=account,
            paused=serializer.validated_data["trading_paused"],
            actor=request.user,
        )
        return Response(self._payload(account))


class PaperEquityHistoryView(APIView):
    """Return daily equity snapshots for one paper account, oldest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        rows = account.equity_snapshots.order_by("recorded_for")[:365]
        return Response(
            [
                {
                    "recorded_for": row.recorded_for.isoformat(),
                    "cash": _text(row.cash),
                    "positions_value": _text(row.positions_value),
                    "equity": _text(row.equity),
                }
                for row in rows
            ]
        )


class PaperControlView(APIView):
    """Read or set the workspace kill switch for automatic paper trading."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        control = PaperTradingControl.objects.filter(
            workspace=membership.workspace
        ).first()
        return Response(
            {
                "auto_trading_paused": bool(control and control.auto_trading_paused),
                "paused_at": (
                    control.paused_at.isoformat()
                    if control and control.paused_at
                    else None
                ),
            }
        )

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = PaperControlSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        control = set_auto_trading_paused(
            workspace=membership.workspace,
            paused=serializer.validated_data["auto_trading_paused"],
            actor=request.user,
        )
        return Response(
            {
                "auto_trading_paused": control.auto_trading_paused,
                "paused_at": (
                    control.paused_at.isoformat() if control.paused_at else None
                ),
            }
        )


class PaperOrderListCreateView(APIView):
    """List a paper account's orders and place a new order."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        orders = account.orders.select_related("instrument").prefetch_related(
            "fills", "events"
        )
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
                stop_price=data.get("stop_price"),
                created_by=request.user,
                client_order_id=data.get("client_order_id"),
                expires_at=data.get("expires_at"),
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        replay = bool(getattr(order, "idempotent_replay", False))
        order = (
            PaperOrder.objects.filter(pk=order.pk)
            .select_related("instrument")
            .prefetch_related("fills", "events")
            .first()
        )
        order.idempotent_replay = replay
        return Response(
            PaperOrderSerializer(order).data,
            status=status.HTTP_200_OK if replay else status.HTTP_201_CREATED,
        )


class PaperStrategyLinkListCreateView(APIView):
    """List strategy links for an account and link a new version."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        links = (
            account.strategy_links.select_related(
                "strategy_version__strategy", "instrument"
            )
        )
        return Response(PaperStrategyLinkSerializer(links, many=True).data)

    def post(self, request, workspace_id, account_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        serializer = PaperStrategyLinkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        version = StrategyVersion.objects.filter(
            pk=data["version_id"],
            strategy__workspace_id=workspace_id,
        ).first()
        if version is None:
            raise NotFound("Strategy version not found.")
        instrument = Instrument.objects.filter(pk=data["instrument_id"]).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})
        broker_connection = None
        broker_connection_id = data.get("broker_connection_id")
        if broker_connection_id:
            from apps.brokers.models import BrokerConnection

            broker_connection = BrokerConnection.objects.filter(
                pk=broker_connection_id, workspace_id=workspace_id
            ).first()
            if broker_connection is None:
                raise DRFValidationError(
                    {"broker_connection_id": "Broker connection not found."}
                )
        try:
            link = create_strategy_link(
                account=account,
                strategy_version=version,
                instrument=instrument,
                timeframe=data["timeframe"],
                quantity=data["quantity"],
                parameters=data.get("parameters") or {},
                route=data.get("route"),
                broker_connection=broker_connection,
                max_order_value=data.get("max_order_value"),
                max_position_value=data.get("max_position_value"),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        link = (
            PaperStrategyLink.objects.filter(pk=link.pk)
            .select_related("strategy_version__strategy", "instrument", "broker_connection")
            .first()
        )
        return Response(
            PaperStrategyLinkSerializer(link).data, status=status.HTTP_201_CREATED
        )


class PaperStrategyLinkDetailView(APIView):
    """Read, update or delete one strategy link of a paper account."""

    permission_classes = [IsAuthenticated]

    def _get_link_or_404(self, workspace_id, account_id, link_id) -> PaperStrategyLink:
        link = (
            PaperStrategyLink.objects.filter(
                pk=link_id,
                account_id=account_id,
                account__workspace_id=workspace_id,
            )
            .select_related("strategy_version__strategy", "instrument", "account")
            .first()
        )
        if link is None:
            raise NotFound("Paper strategy link not found.")
        return link

    def get(self, request, workspace_id, account_id, link_id):
        get_membership_or_404(request.user, workspace_id)
        link = self._get_link_or_404(workspace_id, account_id, link_id)
        return Response(PaperStrategyLinkSerializer(link).data)

    def patch(self, request, workspace_id, account_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        link = self._get_link_or_404(workspace_id, account_id, link_id)
        serializer = PaperStrategyLinkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        broker_connection = None
        if "broker_connection_id" in data:
            broker_connection_id = data.get("broker_connection_id")
            if broker_connection_id:
                from apps.brokers.models import BrokerConnection

                broker_connection = BrokerConnection.objects.filter(
                    pk=broker_connection_id, workspace_id=workspace_id
                ).first()
                if broker_connection is None:
                    raise DRFValidationError(
                        {"broker_connection_id": "Broker connection not found."}
                    )
        try:
            link = update_strategy_link(
                link=link,
                is_active=data.get("is_active"),
                quantity=data.get("quantity"),
                parameters=data.get("parameters"),
                route=data.get("route"),
                broker_connection=(
                    broker_connection if "broker_connection_id" in data else None
                ),
                max_order_value=(
                    data["max_order_value"]
                    if "max_order_value" in data
                    else _UNSET
                ),
                max_position_value=(
                    data["max_position_value"]
                    if "max_position_value" in data
                    else _UNSET
                ),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        link = (
            PaperStrategyLink.objects.filter(pk=link.pk)
            .select_related("strategy_version__strategy", "instrument", "broker_connection")
            .first()
        )
        return Response(PaperStrategyLinkSerializer(link).data)

    def delete(self, request, workspace_id, account_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        link = self._get_link_or_404(workspace_id, account_id, link_id)
        delete_strategy_link(link=link, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PaperStrategyLinkPerformanceView(APIView):
    """Return paper performance and a matching-backtest comparison for one link."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id, link_id):
        get_membership_or_404(request.user, workspace_id)
        link = (
            PaperStrategyLink.objects.filter(
                pk=link_id,
                account_id=account_id,
                account__workspace_id=workspace_id,
            )
            .select_related(
                "account", "strategy_version__strategy", "instrument"
            )
            .first()
        )
        if link is None:
            raise NotFound("Paper strategy link not found.")
        return Response(link_performance(link))


class PaperPerformanceAttributionView(APIView):
    """Aggregate paper performance by strategy and instrument for a workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        from apps.workspaces.models import Workspace

        workspace = Workspace.objects.get(pk=workspace_id)
        return Response(performance_attribution(workspace))


class PaperPortfolioView(APIView):
    """Read or update workspace portfolio limits and current exposures."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(portfolio_snapshot(membership.workspace))

    def patch(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = PortfolioLimitsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            update_portfolio_limits(
                workspace=membership.workspace,
                limits=serializer.validated_data,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(portfolio_snapshot(membership.workspace))


class PaperPortfolioSimulationView(APIView):
    """Simulate a portfolio rebalance and report limit breaches without trading."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        serializer = RebalanceSimulationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = simulate_rebalance(
                workspace=membership.workspace,
                targets=serializer.validated_data["targets"],
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(payload)


class PaperOrderDetailView(APIView):
    """Return one paper order with its fills and lifecycle events."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id, order_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        order = (
            account.orders.filter(pk=order_id)
            .select_related("instrument")
            .prefetch_related("fills", "events")
            .first()
        )
        if order is None:
            raise NotFound("Paper order not found.")
        return Response(PaperOrderSerializer(order).data)


class PaperOrderCancelView(APIView):
    """Cancel an open paper order."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, account_id, order_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        account = _get_account_or_404(workspace_id, account_id)
        order = account.orders.filter(pk=order_id).first()
        if order is None:
            raise NotFound("Paper order not found.")
        try:
            order = cancel_order(account=account, order=order, actor=request.user)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(PaperOrderSerializer(order).data)


class PaperPortfolioOptimizeView(APIView):
    """Compute mean-variance target weights and rebalance order deltas."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        serializer = PortfolioOptimizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            payload = optimize_rebalance(
                workspace=membership.workspace,
                instrument_ids=data["instrument_ids"],
                risk_aversion=data.get("risk_aversion", 1.0),
                max_weight=data.get("max_weight"),
                allow_short=data.get("allow_short", False),
                lookback=data.get("lookback", 252),
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(payload)


class PaperAccountReconciliationView(APIView):
    """Compare stored paper cash, orders, fills and the cash ledger."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        return Response(reconcile_paper_account(account))


class PaperAccountLedgerView(APIView):
    """List the append-only cash ledger entries for one paper account."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, account_id):
        get_membership_or_404(request.user, workspace_id)
        account = _get_account_or_404(workspace_id, account_id)
        entries = PaperLedgerEntry.objects.filter(account=account).order_by("sequence")
        return Response(PaperLedgerEntrySerializer(entries, many=True).data)
