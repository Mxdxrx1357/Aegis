from datetime import timedelta

from django.http import StreamingHttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import Candle, CorporateAction, Instrument, MarketQualityIncident
from .live import refresh_recent_candles
from .quality import check_candle_quality, market_quality_status
from .selectors import DEFAULT_CANDLE_LIMIT, MAX_CANDLE_LIMIT, get_candles, list_instruments
from .serializers import CandleSerializer, CorporateActionSerializer, InstrumentSerializer
from .stream import market_price_events, normalise_symbols, price_snapshot


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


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
    with timezone offset), ``limit`` (default 500, maximum 1000), ``latest``
    (truthy to keep the newest candles in the window instead of the oldest)
    and ``refresh`` (truthy to first pull the newest closed bars from the
    market data provider; throttled per instrument and timeframe, and provider
    failures never fail the read). Candles are returned oldest first. The
    ``X-Aegis-Candle-Status`` response header reports the refresh outcome:
    ``refreshed``, ``throttled``, ``timeframe``, ``unsupported`` or ``error``.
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
        latest = _truthy(params.get("latest"))
        refresh = _truthy(params.get("refresh"))

        refresh_status = None
        if refresh:
            refresh_status = refresh_recent_candles(instrument, timeframe)["status"]

        candles = get_candles(
            instrument=instrument,
            timeframe=timeframe,
            start=start,
            end=end,
            limit=limit,
            latest=latest,
        )
        response = Response(CandleSerializer(candles, many=True).data)
        if refresh_status is not None:
            response["X-Aegis-Candle-Status"] = refresh_status
        return response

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


def _serialize_quality_incident(item: MarketQualityIncident) -> dict:
    return {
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
        "muted_until": item.muted_until.isoformat() if item.muted_until else None,
        "muted_by_email": item.muted_by.email if item.muted_by else None,
        "triage_note": item.triage_note,
    }


class MarketQualityIncidentListView(APIView):
    """List quality incidents. Use ``?status=open|muted|resolved|all``."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = MarketQualityIncident.objects.select_related("instrument", "muted_by")
        status_filter = (request.query_params.get("status") or "open").lower()
        if status_filter == "open":
            queryset = queryset.filter(status=MarketQualityIncident.Status.OPEN)
        elif status_filter == "muted":
            queryset = queryset.filter(status=MarketQualityIncident.Status.MUTED)
        elif status_filter == "resolved":
            queryset = queryset.filter(status=MarketQualityIncident.Status.RESOLVED)
        elif status_filter != "all":
            raise DRFValidationError(
                {"status": "Status must be open, muted, resolved or all."}
            )
        return Response(
            [_serialize_quality_incident(item) for item in queryset[:200]]
        )


class MarketQualityIncidentResolveView(APIView):
    """Close one quality incident as resolved."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        incident = (
            MarketQualityIncident.objects.select_related("instrument", "muted_by")
            .filter(pk=pk)
            .first()
        )
        if incident is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        note = str(request.data.get("note") or "").strip()
        if len(note) > 250:
            raise DRFValidationError({"note": "Note must be 250 characters or less."})
        incident.status = MarketQualityIncident.Status.RESOLVED
        incident.resolved_at = timezone.now()
        incident.muted_until = None
        incident.muted_by = None
        incident.triage_note = note
        incident.save(
            update_fields=[
                "status",
                "resolved_at",
                "muted_until",
                "muted_by",
                "triage_note",
            ]
        )
        return Response(_serialize_quality_incident(incident))


class MarketQualityIncidentMuteView(APIView):
    """Mute one quality incident for a number of minutes."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        incident = (
            MarketQualityIncident.objects.select_related("instrument", "muted_by")
            .filter(pk=pk)
            .first()
        )
        if incident is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        raw_minutes = request.data.get("minutes", 60)
        try:
            minutes = int(raw_minutes)
        except (TypeError, ValueError):
            raise DRFValidationError({"minutes": "Minutes must be a whole number."})
        if minutes < 1 or minutes > 10080:
            raise DRFValidationError(
                {"minutes": "Minutes must be between 1 and 10080 (7 days)."}
            )
        note = str(request.data.get("note") or "").strip()
        if len(note) > 250:
            raise DRFValidationError({"note": "Note must be 250 characters or less."})
        incident.status = MarketQualityIncident.Status.MUTED
        incident.muted_until = timezone.now() + timedelta(minutes=minutes)
        incident.muted_by = request.user
        incident.resolved_at = None
        incident.triage_note = note
        incident.save(
            update_fields=[
                "status",
                "muted_until",
                "muted_by",
                "resolved_at",
                "triage_note",
            ]
        )
        return Response(_serialize_quality_incident(incident))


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


class MarketPriceSnapshotView(APIView):
    """Return the latest cached live price for one or more symbols."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        symbols = normalise_symbols(
            (request.query_params.get("symbols") or "").split(",")
        )
        if not symbols:
            raise DRFValidationError({"symbols": "Provide at least one symbol."})
        return Response(price_snapshot(symbols))


class MarketPriceStreamView(APIView):
    """Server-sent events with live cached prices for requested symbols."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        symbols = normalise_symbols(
            (request.query_params.get("symbols") or "").split(",")
        )
        if not symbols:
            raise DRFValidationError({"symbols": "Provide at least one symbol."})
        try:
            max_events = int(request.query_params.get("max_events", "0"))
        except (TypeError, ValueError):
            max_events = 0
        max_events = max(0, min(max_events, 100))
        response = StreamingHttpResponse(
            market_price_events(symbols, max_events=max_events),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
