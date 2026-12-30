"""Workspace-scoped API views for backtests.

Non-members get 404. Viewers can read runs; owners, admins and members can
submit a backtest. Submission validates the input and stores a pending run.
A Celery task executes it. If the queue is unavailable, the run is stored as
failed and the API returns 503.
"""

import csv
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from django.http import HttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.markets.models import Instrument
from django.utils.dateparse import parse_datetime
from apps.strategies.models import Strategy, StrategyVersion
from apps.workspaces.access import get_membership_or_404, require_write_role

from .batches import (
    create_parameter_sweep,
    create_portfolio_backtest,
    create_walk_forward,
)
from .experiment_export import (
    bundle_filename,
    bundle_json,
    bundle_runs_csv,
    export_experiment_bundle,
)
from .experiments import (
    attach_experiment_run,
    pre_register_experiment,
    register_batch_experiment,
    register_experiment,
    verify_experiment,
)
from .models import (
    BacktestBatch,
    BacktestRun,
    Experiment,
    ExperimentVerification,
    PortfolioBacktest,
)
from .serializers import (
    BacktestBatchSerializer,
    BacktestCreateSerializer,
    BacktestRunDetailSerializer,
    BacktestRunListSerializer,
    BacktestSweepCreateSerializer,
    BacktestWalkForwardCreateSerializer,
    ExperimentAttachSerializer,
    ExperimentPreRegisterSerializer,
    ExperimentRegisterSerializer,
    ExperimentSerializer,
    ExperimentVerificationSerializer,
    PortfolioBacktestCreateSerializer,
    PortfolioBacktestSerializer,
)
from .services import (
    BacktestExecutionError,
    backtest_candle_range,
    backtest_data_quality,
    create_backtest_run,
    verify_backtest_run,
)
from .tasks import (
    BacktestQueueError,
    enqueue_backtest,
    enqueue_batch,
    enqueue_portfolio,
)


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
                max_participation_rate=data.get("max_participation_rate"),
                market_impact_bps=data.get("market_impact_bps", Decimal("0")),
                limit_offset_bps=data.get("limit_offset_bps"),
                engine=data.get("engine", BacktestRun.Engine.BAR),
                order_time_to_live_bars=data.get("order_time_to_live_bars"),
                signal_timeframe=data.get("signal_timeframe", ""),
                parameters=data.get("parameters") or {},
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc

        if getattr(run, "cache_hit", False):
            return Response(
                BacktestRunDetailSerializer(run).data, status=status.HTTP_200_OK
            )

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


class BacktestCompareView(APIView):
    """Compare two to five backtest runs side by side."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        raw_ids = request.query_params.get("ids", "")
        ids = [part.strip() for part in raw_ids.split(",") if part.strip()]
        if len(ids) < 2 or len(ids) > 5:
            raise DRFValidationError({"ids": "Provide between 2 and 5 backtest run ids."})
        if len(set(ids)) != len(ids):
            raise DRFValidationError({"ids": "Remove duplicate backtest run ids."})

        runs = list(
            BacktestRun.objects.filter(workspace_id=workspace_id, pk__in=ids)
            .select_related("strategy_version__strategy", "instrument")
        )
        by_id = {str(run.id): run for run in runs}
        missing = [run_id for run_id in ids if run_id not in by_id]
        if missing:
            raise NotFound("Backtest run not found.")
        ordered = [by_id[run_id] for run_id in ids]
        data = BacktestRunDetailSerializer(ordered, many=True).data
        return Response({"runs": data})


class BacktestVerifyView(APIView):
    """Rerun a completed backtest from stored inputs and compare results."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, run_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        run = (
            BacktestRun.objects.filter(workspace_id=workspace_id, pk=run_id)
            .select_related("strategy_version__strategy", "instrument", "workspace")
            .first()
        )
        if run is None:
            raise NotFound("Backtest run not found.")
        from .tasks import get_runner

        try:
            result = verify_backtest_run(run, runner=get_runner())
        except BacktestExecutionError as exc:
            raise DRFValidationError({"detail": str(exc)}) from exc
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(result)


class BacktestReplayView(APIView):
    """Return a bar-by-bar replay of a backtest run."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, run_id):
        get_membership_or_404(request.user, workspace_id)
        run = BacktestRun.objects.filter(workspace_id=workspace_id, pk=run_id).first()
        if run is None:
            raise NotFound("Backtest run not found.")
        bars = []
        for index, point in enumerate(run.equity_curve or []):
            timestamp = point[0] if isinstance(point, (list, tuple)) else None
            equity = point[1] if isinstance(point, (list, tuple)) else point
            bars.append({"index": index, "timestamp": timestamp, "equity": equity})
        return Response(
            {"run_id": str(run.id), "bars": bars, "trades": run.trades}
        )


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


def _resolve_submission(workspace_id, data):
    """Resolve strategy, version and instrument IDs shared by batch requests."""
    strategy = Strategy.objects.filter(
        workspace_id=workspace_id, pk=data["strategy_id"]
    ).first()
    if strategy is None:
        raise NotFound("Strategy not found.")
    version = StrategyVersion.objects.filter(
        pk=data["version_id"], strategy=strategy, strategy__workspace_id=workspace_id
    ).first()
    if version is None:
        raise NotFound("Strategy version not found.")
    instrument = Instrument.objects.filter(pk=data["instrument_id"]).first()
    if instrument is None:
        raise DRFValidationError({"instrument_id": "Instrument not found."})
    return version, instrument


class BacktestSweepListCreateView(APIView):
    """List batch studies and create a parameter sweep or walk-forward study."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "backtest_submit"

    def get_throttles(self):
        if self.request.method == "POST":
            return [ScopedRateThrottle()]
        return []

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        kind = request.query_params.get("kind")
        batches = BacktestBatch.objects.filter(workspace_id=workspace_id)
        if kind in (BacktestBatch.Kind.SWEEP, BacktestBatch.Kind.WALKFORWARD):
            batches = batches.filter(kind=kind)
        return Response(BacktestBatchSerializer(batches, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        is_walkforward = (
            (request.data.get("kind") == "walkforward")
            or request.query_params.get("kind") == "walkforward"
            or "train_bars" in request.data
        )
        serializer_class = (
            BacktestWalkForwardCreateSerializer if is_walkforward else BacktestSweepCreateSerializer
        )
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        version, instrument = _resolve_submission(workspace_id, data)
        try:
            if is_walkforward:
                batch = create_walk_forward(
                    workspace=membership.workspace,
                    strategy_version=version,
                    instrument=instrument,
                    timeframe=data["timeframe"],
                    start=data["start"],
                    end=data["end"],
                    parameter_grid=data["parameter_grid"],
                    train_bars=data.get("train_bars", 60),
                    test_bars=data.get("test_bars", 20),
                    initial_capital=data["initial_capital"],
                    fee_rate=data["fee_rate"],
                    slippage_bps=data["slippage_bps"],
                    engine=data.get("engine", BacktestRun.Engine.BAR),
                    order_time_to_live_bars=data.get("order_time_to_live_bars"),
                    experiment_name=data.get("experiment_name", ""),
                    hypothesis=data.get("hypothesis", ""),
                    created_by=request.user,
                )
            else:
                batch = create_parameter_sweep(
                    workspace=membership.workspace,
                    strategy_version=version,
                    instrument=instrument,
                    timeframe=data["timeframe"],
                    start=data["start"],
                    end=data["end"],
                    parameter_grid=data["parameter_grid"],
                    initial_capital=data["initial_capital"],
                    fee_rate=data["fee_rate"],
                    slippage_bps=data["slippage_bps"],
                    engine=data.get("engine", BacktestRun.Engine.BAR),
                    order_time_to_live_bars=data.get("order_time_to_live_bars"),
                    experiment_name=data.get("experiment_name", ""),
                    hypothesis=data.get("hypothesis", ""),
                    created_by=request.user,
                )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        try:
            enqueue_batch(batch)
        except BacktestQueueError as exc:
            batch.refresh_from_db()
            return Response(
                {"id": str(batch.id), "detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        batch.refresh_from_db()
        return Response(BacktestBatchSerializer(batch).data, status=status.HTTP_202_ACCEPTED)


class BacktestBatchDetailView(APIView):
    """Return one batch study with its run summaries and ranking."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, batch_id):
        get_membership_or_404(request.user, workspace_id)
        batch = BacktestBatch.objects.filter(workspace_id=workspace_id, pk=batch_id).first()
        if batch is None:
            raise NotFound("Backtest batch not found.")
        payload = BacktestBatchSerializer(batch).data
        runs = BacktestRun.objects.filter(
            workspace_id=workspace_id, batch_id=batch.id
        ).select_related("strategy_version__strategy", "instrument")
        payload["runs"] = BacktestRunListSerializer(runs, many=True).data
        return Response(payload)


class PortfolioBacktestListCreateView(APIView):
    """List portfolio backtests and submit a new multi-leg backtest."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "backtest_submit"

    def get_throttles(self):
        if self.request.method == "POST":
            return [ScopedRateThrottle()]
        return []

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        portfolios = PortfolioBacktest.objects.filter(workspace_id=workspace_id)
        return Response(PortfolioBacktestSerializer(portfolios, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        data_in = dict(request.data)
        data_in.pop("strategy_id", None)
        data_in.pop("version_id", None)
        data_in.pop("instrument_id", None)
        data_in.pop("parameters", None)
        serializer = PortfolioBacktestCreateSerializer(data=data_in)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            portfolio = create_portfolio_backtest(
                workspace=membership.workspace,
                name=data.get("name", ""),
                timeframe=data["timeframe"],
                start=data["start"],
                end=data["end"],
                legs=data["legs"],
                initial_capital=data["initial_capital"],
                fee_rate=data["fee_rate"],
                slippage_bps=data["slippage_bps"],
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        try:
            enqueue_portfolio(portfolio)
        except BacktestQueueError as exc:
            portfolio.refresh_from_db()
            return Response(
                {"id": str(portfolio.id), "detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        portfolio.refresh_from_db()
        return Response(
            PortfolioBacktestSerializer(portfolio).data, status=status.HTTP_202_ACCEPTED
        )


class PortfolioBacktestDetailView(APIView):
    """Return one portfolio backtest with legs and combined equity."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, portfolio_id):
        get_membership_or_404(request.user, workspace_id)
        portfolio = PortfolioBacktest.objects.filter(
            workspace_id=workspace_id, pk=portfolio_id
        ).first()
        if portfolio is None:
            raise NotFound("Portfolio backtest not found.")
        return Response(PortfolioBacktestSerializer(portfolio).data)


class BacktestDataQualityView(APIView):
    """Report candle coverage for one backtest input range."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        instrument_id = request.query_params.get("instrument_id")
        timeframe = request.query_params.get("timeframe")
        start = parse_datetime(request.query_params.get("start") or "")
        end = parse_datetime(request.query_params.get("end") or "")
        if not instrument_id or not timeframe or not start or not end:
            raise DRFValidationError(
                {"detail": "instrument_id, timeframe, start and end are required."}
            )
        instrument = Instrument.objects.filter(pk=instrument_id).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})
        try:
            report = backtest_data_quality(
                instrument=instrument,
                timeframe=timeframe,
                start=start,
                end=end,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(report)


class BacktestCandleRangeView(APIView):
    """Report the stored candle coverage for one instrument and timeframe."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        instrument_id = request.query_params.get("instrument_id")
        timeframe = request.query_params.get("timeframe")
        if not instrument_id or not timeframe:
            raise DRFValidationError(
                {"detail": "instrument_id and timeframe are required."}
            )
        instrument = Instrument.objects.filter(pk=instrument_id).first()
        if instrument is None:
            raise DRFValidationError({"instrument_id": "Instrument not found."})
        try:
            report = backtest_candle_range(instrument=instrument, timeframe=timeframe)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(report)


class ExperimentListCreateView(APIView):
    """List registered research experiments and register a completed run."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        experiments = Experiment.objects.filter(workspace_id=workspace_id).prefetch_related(
            Prefetch(
                "verifications",
                queryset=ExperimentVerification.objects.order_by(
                    "-created_at", "-id"
                ),
                to_attr="latest_verifications",
            )
        )
        return Response(ExperimentSerializer(experiments, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = ExperimentRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("batch_id"):
            batch = BacktestBatch.objects.filter(
                pk=data["batch_id"], workspace_id=workspace_id
            ).first()
            if batch is None:
                raise NotFound("Backtest batch not found.")
            try:
                experiment, created = register_batch_experiment(
                    workspace=membership.workspace,
                    batch=batch,
                    name=data.get("name", ""),
                    hypothesis=data.get("hypothesis", ""),
                    created_by=request.user,
                )
            except DjangoValidationError as exc:
                raise _to_drf_error(exc) from exc
        else:
            run = (
                BacktestRun.objects.filter(pk=data["run_id"])
                .select_related("strategy_version__strategy", "instrument", "workspace")
                .first()
            )
            if run is None or run.workspace_id != workspace_id:
                raise NotFound("Backtest run not found.")
            try:
                experiment, created = register_experiment(
                    workspace=membership.workspace,
                    run=run,
                    name=data.get("name", ""),
                    hypothesis=data.get("hypothesis", ""),
                    created_by=request.user,
                )
            except DjangoValidationError as exc:
                raise _to_drf_error(exc) from exc
        payload = ExperimentSerializer(experiment).data
        payload["created"] = created
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ExperimentDetailView(APIView):
    """One registered experiment with its definition, hashes and metrics."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, experiment_id):
        get_membership_or_404(request.user, workspace_id)
        experiment = Experiment.objects.filter(
            workspace_id=workspace_id, pk=experiment_id
        ).first()
        if experiment is None:
            raise NotFound("Experiment not found.")
        return Response(ExperimentSerializer(experiment).data)


class ExperimentPreRegisterView(APIView):
    """Pin a planned single backtest as an experiment before it has run."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "backtest_submit"

    def get_throttles(self):
        if self.request.method == "POST":
            return [ScopedRateThrottle()]
        return []

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = ExperimentPreRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        version, instrument = _resolve_submission(workspace_id, data)
        try:
            experiment, created = pre_register_experiment(
                workspace=membership.workspace,
                strategy_version=version,
                instrument=instrument,
                timeframe=data["timeframe"],
                signal_timeframe=data.get("signal_timeframe", ""),
                start=data["start"],
                end=data["end"],
                initial_capital=data["initial_capital"],
                fee_rate=data["fee_rate"],
                slippage_bps=data["slippage_bps"],
                max_participation_rate=data.get("max_participation_rate"),
                market_impact_bps=data.get("market_impact_bps", Decimal("0")),
                limit_offset_bps=data.get("limit_offset_bps"),
                engine=data.get("engine", BacktestRun.Engine.BAR),
                order_time_to_live_bars=data.get("order_time_to_live_bars"),
                parameters=data.get("parameters"),
                name=data.get("name", ""),
                hypothesis=data.get("hypothesis", ""),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        payload = ExperimentSerializer(experiment).data
        payload["created"] = created
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ExperimentAttachView(APIView):
    """Attach a completed backtest run to a pre-registered experiment."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, experiment_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        experiment = Experiment.objects.filter(
            workspace_id=workspace_id, pk=experiment_id
        ).first()
        if experiment is None:
            raise NotFound("Experiment not found.")
        serializer = ExperimentAttachSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        run = (
            BacktestRun.objects.filter(
                pk=serializer.validated_data["run_id"], workspace_id=workspace_id
            )
            .select_related("strategy_version__strategy", "instrument", "workspace")
            .first()
        )
        if run is None:
            raise NotFound("Backtest run not found.")
        try:
            experiment = attach_experiment_run(
                experiment=experiment, run=run, actor=request.user
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        payload = ExperimentSerializer(experiment).data
        payload["attached"] = experiment.run_id is not None
        return Response(payload)


class ExperimentExportView(APIView):
    """Download an archival JSON bundle or runs CSV for one experiment."""

    # We use ?format= ourselves, so bypass DRF content negotiation.
    format_kwarg = None

    def perform_content_negotiation(self, request, force=False):
        from rest_framework.renderers import JSONRenderer

        return JSONRenderer(), "application/json"

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, experiment_id):
        get_membership_or_404(request.user, workspace_id)
        experiment = (
            Experiment.objects.filter(workspace_id=workspace_id, pk=experiment_id)
            .select_related("workspace")
            .first()
        )
        if experiment is None:
            raise NotFound("Experiment not found.")
        fmt = (request.query_params.get("format") or "json").lower()
        if fmt not in ("json", "csv"):
            raise DRFValidationError({"format": "Use json or csv."})
        bundle = export_experiment_bundle(experiment, actor=request.user)
        if fmt == "csv":
            payload = bundle_runs_csv(bundle)
            content_type = "text/csv; charset=utf-8"
        else:
            payload = bundle_json(bundle)
            content_type = "application/json; charset=utf-8"
        response = HttpResponse(payload, content_type=content_type)
        response["Content-Disposition"] = (
            f'attachment; filename="{bundle_filename(experiment, fmt)}"'
        )
        response["X-Aegis-Bundle-Checksum"] = bundle["checksum"]
        return response


class ExperimentVerifyView(APIView):
    """Rerun an experiment's pinned backtest and report reproducibility."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, experiment_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        experiment = (
            Experiment.objects.filter(workspace_id=workspace_id, pk=experiment_id)
            .select_related(
                "workspace",
                "run__strategy_version__strategy",
                "run__instrument",
            )
            .first()
        )
        if experiment is None:
            raise NotFound("Experiment not found.")
        from .tasks import get_runner

        try:
            result = verify_experiment(
                experiment, runner=get_runner(), actor=request.user
            )
        except BacktestExecutionError as exc:
            raise DRFValidationError({"detail": str(exc)}) from exc
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(result)


class ExperimentVerificationListView(APIView):
    """Stored verification history of one experiment, newest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, experiment_id):
        get_membership_or_404(request.user, workspace_id)
        experiment = Experiment.objects.filter(
            workspace_id=workspace_id, pk=experiment_id
        ).first()
        if experiment is None:
            raise NotFound("Experiment not found.")
        reports = experiment.verifications.select_related("verified_by").all()
        return Response(
            ExperimentVerificationSerializer(reports, many=True).data
        )
