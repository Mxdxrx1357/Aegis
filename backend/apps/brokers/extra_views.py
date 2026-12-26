"""Broker views for live approval, streaming, reconciliation and incidents."""

import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workspaces.access import get_membership_or_404, require_write_role

from .broker_ops import (
    acknowledge_incident,
    reconcile_broker_connection,
    resolve_incident,
)
from .models import (
    BrokerConnection,
    BrokerIncident,
    BrokerReconciliationReport,
    BrokerStrategyLink,
)
from .serializers import (
    BrokerConnectionSerializer,
    BrokerIncidentSerializer,
    BrokerLiveApprovalSerializer,
    BrokerReconciliationReportSerializer,
)
from .services import (
    approve_live_approval,
    live_link_readiness,
    live_promotion_checklist,
    kill_switch_drill,
    live_kill_switch_status,
    strategy_link_performance,
    pause_live_trading,
    reject_live_approval,
    request_live_approval,
    resume_live_trading,
)
from .stream import broker_stream_events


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


class WorkspaceBrokerKillSwitchView(APIView):
    """Read, pause or resume the workspace live broker kill switch.

    Pausing live trading also cancels all open broker orders in the workspace.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(live_kill_switch_status(membership.workspace))

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        action = str(request.data.get("action") or "pause").strip().lower()
        if action == "pause":
            payload = pause_live_trading(
                workspace=membership.workspace,
                actor=request.user,
                reason=str(request.data.get("reason") or ""),
            )
        elif action == "resume":
            payload = resume_live_trading(
                workspace=membership.workspace, actor=request.user
            )
        else:
            raise DRFValidationError(
                {"action": "Action must be pause or resume."}
            )
        return Response(payload)


class BrokerLiveApprovalView(APIView):
    """Request, approve or reject live mode on one connection.

    The requester and the approver must be different workspace members.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, connection_id, action):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        serializer = BrokerLiveApprovalSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            if action == "request":
                connection = request_live_approval(connection, actor=request.user)
            elif action == "approve":
                if membership.role not in {"owner", "admin"}:
                    raise DRFValidationError(
                        {"detail": "Only a workspace owner or admin can approve live mode."}
                    )
                connection = approve_live_approval(
                    connection,
                    request.user,
                    accept_risk=bool(data.get("accept_risk")),
                )
            elif action == "reject":
                if membership.role not in {"owner", "admin"}:
                    raise DRFValidationError(
                        {"detail": "Only a workspace owner or admin can reject live mode."}
                    )
                connection = reject_live_approval(
                    connection, request.user, reason=data.get("reason", "")
                )
            else:
                raise NotFound("Unknown live approval action.")
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(BrokerConnectionSerializer(connection).data)


class BrokerPromotionChecklistView(APIView):
    """Readiness checklist for promoting a broker connection to live."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        version_id = (request.query_params.get("strategy_version_id") or "").strip()
        if not version_id:
            return Response(live_promotion_checklist(connection))
        from apps.strategies.models import StrategyVersion

        version = StrategyVersion.objects.filter(
            pk=version_id, strategy__workspace_id=workspace_id
        ).first()
        if version is None:
            raise NotFound("Strategy version not found.")
        return Response(live_link_readiness(connection, version))


class BrokerStrategyLinkReadinessView(APIView):
    """Readiness checklist for one broker strategy link."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, link_id):
        get_membership_or_404(request.user, workspace_id)
        link = BrokerStrategyLink.objects.select_related(
            "connection", "strategy_version"
        ).filter(pk=link_id, connection__workspace_id=workspace_id).first()
        if link is None:
            raise NotFound("Strategy link not found.")
        return Response(
            {"link_id": str(link.pk), **live_link_readiness(link.connection, link.strategy_version)}
        )


class BrokerStrategyLinkPerformanceView(APIView):
    """Aggregated performance for one broker strategy link."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        link = BrokerStrategyLink.objects.filter(
            pk=link_id, connection__workspace_id=workspace_id
        ).first()
        if link is None:
            from rest_framework.exceptions import NotFound

            raise NotFound("Strategy link not found.")
        return Response(strategy_link_performance(link))


class WorkspaceBrokerKillSwitchDrillView(APIView):
    """Read-only drill report for the workspace kill switch."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(kill_switch_drill(membership.workspace))


class BrokerStreamView(APIView):
    """Server-sent events with live positions, account and orders."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        if not connection.is_active:
            raise DRFValidationError({"detail": "This connection is disabled."})
        try:
            max_events = int(request.query_params.get("max_events", "0"))
        except (TypeError, ValueError):
            max_events = 0
        max_events = max(0, min(max_events, 100))
        response = StreamingHttpResponse(
            broker_stream_events(connection, max_events=max_events),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


class BrokerReconciliationView(APIView):
    """Run and list reconciliation reports for one connection."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id):
        get_membership_or_404(request.user, workspace_id)
        connection = _get_connection_or_404(workspace_id, connection_id)
        reports = connection.reconciliations.order_by("-created_at", "-id")[:20]
        return Response(BrokerReconciliationReportSerializer(reports, many=True).data)

    def post(self, request, workspace_id, connection_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        connection = _get_connection_or_404(workspace_id, connection_id)
        auto_fix = bool(request.data.get("auto_fix", False)) if hasattr(request, "data") else False
        report = reconcile_broker_connection(
            connection, actor=request.user, auto_fix=auto_fix
        )
        return Response(
            BrokerReconciliationReportSerializer(report).data,
            status=status.HTTP_201_CREATED,
        )


class BrokerIncidentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, connection_id=None):
        get_membership_or_404(request.user, workspace_id)
        incidents = BrokerIncident.objects.filter(
            connection__workspace_id=workspace_id
        ).select_related("connection", "acknowledged_by", "resolved_by")
        if connection_id is not None:
            connection = _get_connection_or_404(workspace_id, connection_id)
            incidents = incidents.filter(connection=connection)
        return Response(BrokerIncidentSerializer(incidents[:100], many=True).data)


class BrokerIncidentActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, incident_id, action):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        incident = (
            BrokerIncident.objects.select_related("connection")
            .filter(pk=incident_id, connection__workspace_id=workspace_id)
            .first()
        )
        if incident is None:
            raise NotFound("Broker incident not found.")
        if action == "acknowledge":
            incident = acknowledge_incident(incident, actor=request.user)
        elif action == "resolve":
            incident = resolve_incident(incident, actor=request.user)
        else:
            raise NotFound("Unknown incident action.")
        return Response(BrokerIncidentSerializer(incident).data)
