from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import Candle, CorporateAction, Instrument, MarketQualityIncident
from .quality import check_candle_quality, market_quality_status
from .selectors import DEFAULT_CANDLE_LIMIT, MAX_CANDLE_LIMIT, get_candles, list_instruments
from .serializers import CandleSerializer, CorporateActionSerializer, InstrumentSerializer


class InstrumentListView(ListAPIView):
    """List instruments. Shared market data: any signed-in user can read it."""

    serializer_class = InstrumentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        params = self.request.query_params
        market = params.get("market")
        if market is not None:
            market = market.strip().upper()
            if market not in Instrument.Market.values:
                raise DRFValidationError(
                    {
                        "market": "Unknown market. Use one of: "
                        f"{', '.join(Instrument.Market.values)}."
                    }
                )
        return list_instruments(
            market=market,
            exchange=params.get("exchange"),
            search=params.get("search"),
        )


class InstrumentDetailView(RetrieveAPIView):
    """Return one instrument by its UUID."""

    queryset = Instrument.objects.all()
    serializer_class = InstrumentSerializer
    permission_classes = [IsAuthenticated]


class CandleListView(APIView):
    """Return historical candles for one instrument.

    Query parameters: ``timeframe`` (required), ``start`` and ``end`` (ISO 8601
    with timezone offset), ``limit`` (default 500, maximum 1000). Candles are
    returned oldest first.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "candle_read"

    def get(self, request, pk):
        try:
            instrument = Instrument.objects.get(pk=pk)
        except Instrument.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

        params = request.query_params
        timeframe = params.get("timeframe")
        if not timeframe:
            raise DRFValidationError({"timeframe": "This query parameter is required."})
        if timeframe not in Candle.Timeframe.values:
            raise DRFValidationError(
                {
                    "timeframe": "Unknown timeframe. Use one of: "
                    f"{', '.join(Candle.Timeframe.values)}."
                }
            )

        start = self._parse_datetime(params.get("start"), "start")
        end = self._parse_datetime(params.get("end"), "end")
        limit = self._parse_limit(params.get("limit"))

        candles = get_candles(
            instrument=instrument,
            timeframe=timeframe,
            start=start,
            end=end,
            limit=limit,
        )
        return Response(CandleSerializer(candles, many=True).data)

    @staticmethod
    def _parse_datetime(raw: str | None, field: str):
        if raw is None or raw == "":
            return None
        value = parse_datetime(raw)
        if value is None:
            raise DRFValidationError(
                {field: "Use an ISO 8601 datetime, for example 2025-01-01T12:00:00Z."}
            )
        if value.tzinfo is None:
            raise DRFValidationError(
                {field: "Datetime must include a timezone offset, for example Z or +00:00."}
            )
        return value

    @staticmethod
    def _parse_limit(raw: str | None) -> int:
        if raw is None or raw == "":
            return DEFAULT_CANDLE_LIMIT
        try:
            limit = int(raw)
        except (TypeError, ValueError) as exc:
            raise DRFValidationError({"limit": "Limit must be a whole number."}) from exc
        if limit < 1:
            raise DRFValidationError({"limit": "Limit must be at least 1."})
        return min(limit, MAX_CANDLE_LIMIT)


class CorporateActionListView(ListAPIView):
    """List corporate actions for one instrument, oldest ex-date first."""

    serializer_class = CorporateActionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        from django.shortcuts import get_object_or_404

        instrument = get_object_or_404(Instrument, pk=self.kwargs["pk"])
        return CorporateAction.objects.filter(instrument=instrument).order_by("ex_date", "id")


class MarketQualityView(APIView):
    """Return quality status for every active market and instrument."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(market_quality_status())


class MarketQualityIncidentListView(APIView):
    """List quality incidents. Use ``?status=open|resolved|all``."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = MarketQualityIncident.objects.select_related("instrument")
        status_filter = (request.query_params.get("status") or "open").lower()
        if status_filter == "open":
            queryset = queryset.filter(status=MarketQualityIncident.Status.OPEN)
        elif status_filter == "resolved":
            queryset = queryset.filter(status=MarketQualityIncident.Status.RESOLVED)
        elif status_filter != "all":
            raise DRFValidationError({"status": "Status must be open, resolved or all."})
        return Response(
            [
                {
                    "id": str(item.id),
                    "instrument_id": str(item.instrument_id),
                    "symbol": item.instrument.symbol,
                    "exchange": item.instrument.exchange,
                    "timeframe": item.timeframe,
                    "reason": item.reason,
                    "status": item.status,
                    "summary": item.summary,
                    "details": item.details,
                    "opened_at": item.opened_at.isoformat(),
                    "last_seen_at": item.last_seen_at.isoformat(),
                    "resolved_at": item.resolved_at.isoformat() if item.resolved_at else None,
                }
                for item in queryset[:200]
            ]
        )


class CandleQualityView(APIView):
    """Return a read-only quality summary for one instrument and timeframe."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            instrument = Instrument.objects.get(pk=pk)
        except Instrument.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        timeframe = request.query_params.get("timeframe")
        if not timeframe:
            raise DRFValidationError({"timeframe": "This query parameter is required."})
        if timeframe not in Candle.Timeframe.values:
            raise DRFValidationError(
                {
                    "timeframe": "Unknown timeframe. Use one of: "
                    f"{', '.join(Candle.Timeframe.values)}."
                }
            )
        return Response(check_candle_quality(instrument, timeframe))
