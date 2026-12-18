"""Workspace-scoped API views for backtests.

Non-members get 404. Viewers can read runs; owners, admins and members can
submit a backtest. Submission validates the input and stores a pending run.
A Celery task executes it. If the queue is unavailable, the run is stored as
failed and the API returns 503.
"""

import csv

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.markets.models import Instrument
from apps.strategies.models import Strategy, StrategyVersion
from apps.workspaces.access import get_membership_or_404, require_write_role

from .models import BacktestRun
from .serializers import (
    BacktestCreateSerializer,
    BacktestRunDetailSerializer,
    BacktestRunListSerializer,
)
from .services import create_backtest_run
from .tasks import BacktestQueueError, enqueue_backtest


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


class BacktestListCreateView(APIView):
    """List backtest runs in a workspace and submit a new backtest."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "backtest_submit"

    def get_throttles(self):
        if self.request.method == "POST":
            return [ScopedRateThrottle()]
        return []

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        runs = BacktestRun.objects.filter(workspace_id=workspace_id).select_related(
            "strategy_version__strategy", "instrument"
        )
        return Response(BacktestRunListSerializer(runs, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = BacktestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        strategy = Strategy.objects.filter(
            workspace_id=workspace_id, pk=data["strategy_id"]
        ).first()
        if strategy is None:
            raise NotFound("Strategy not found.")
        version = StrategyVersion.objects.filter(
            pk=data["version_id"],
            strategy=strategy,
            strategy__workspace_id=workspace_id,
        ).first()
        if version is None:
            raise NotFound("Strategy version not found.")
        instrument = Instrument.objects.filter(pk=data["instrument_id"]).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})

        try:
            run = create_backtest_run(
                workspace=membership.workspace,
                strategy_version=version,
                instrument=instrument,
                timeframe=data["timeframe"],
                start=data["start"],
                end=data["end"],
                initial_capital=data["initial_capital"],
                fee_rate=data["fee_rate"],
                slippage_bps=data["slippage_bps"],
                parameters=data.get("parameters") or {},
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc

        try:
            enqueue_backtest(run)
        except BacktestQueueError as exc:
            run.refresh_from_db()
            return Response(
                {"id": str(run.id), "detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        run.refresh_from_db()
        return Response(
            BacktestRunDetailSerializer(run).data, status=status.HTTP_202_ACCEPTED
        )


class BacktestDetailView(APIView):
    """Return one backtest run with its equity curve and trades."""

    permission_classes = [IsAuthenticated]

    def _get_run_or_404(self, workspace_id, run_id) -> BacktestRun:
        run = (
            BacktestRun.objects.filter(workspace_id=workspace_id, pk=run_id)
            .select_related("strategy_version__strategy", "instrument")
            .first()
        )
        if run is None:
            raise NotFound("Backtest run not found.")
        return run

    def get(self, request, workspace_id, run_id):
        get_membership_or_404(request.user, workspace_id)
        run = self._get_run_or_404(workspace_id, run_id)
        return Response(BacktestRunDetailSerializer(run).data)


class BacktestTradesExportView(APIView):
    """Download the stored trades of one backtest run as CSV."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, run_id):
        get_membership_or_404(request.user, workspace_id)
        run = (
            BacktestRun.objects.filter(workspace_id=workspace_id, pk=run_id).first()
        )
        if run is None:
            raise NotFound("Backtest run not found.")
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="backtest-{run.id}-trades.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(["timestamp", "side", "quantity", "price", "fee"])
        for trade in run.trades or []:
            writer.writerow(
                [
                    trade.get("timestamp", ""),
                    trade.get("side", ""),
                    trade.get("quantity", ""),
                    trade.get("price", ""),
                    trade.get("fee", ""),
                ]
            )
        return response
