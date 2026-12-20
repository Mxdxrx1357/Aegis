from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .access import get_membership_or_404, require_write_role
from .models import Alert, AuditLog, Membership, Workspace, WorkspaceNotificationSettings
from .serializers import (
    AlertSerializer,
    AuditLogSerializer,
    NotificationSettingsSerializer,
    NotificationSettingsUpdateSerializer,
    WorkspaceCreateSerializer,
    WorkspaceSerializer,
)
from .services import (
    create_workspace,
    resolve_alert,
    update_notification_settings,
)


class WorkspaceListCreateView(APIView):
    """List the caller's workspaces and create a new workspace.

    The list shows only workspaces where the caller has a membership. The
    owner of a new workspace is always the caller.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        workspaces = (
            Workspace.objects.filter(memberships__user=request.user)
            .annotate(caller_role=F("memberships__role"))
            .order_by("name")
        )
        return Response(WorkspaceSerializer(workspaces, many=True).data)

    def post(self, request):
        serializer = WorkspaceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            workspace = create_workspace(
                name=data["name"],
                slug=data.get("slug") or None,
                owner=request.user,
            )
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise DRFValidationError(exc.message_dict) from exc
            raise DRFValidationError({"detail": exc.messages}) from exc

        workspace.caller_role = Membership.Role.OWNER
        return Response(WorkspaceSerializer(workspace).data, status=status.HTTP_201_CREATED)


class WorkspaceAuditListView(APIView):
    """List recent audit events for one workspace, newest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = AuditLog.objects.filter(workspace=membership.workspace).select_related(
            "actor"
        )
        action = (request.query_params.get("action") or "").strip()
        if action:
            queryset = queryset.filter(action=action)
        try:
            limit = int(request.query_params.get("limit", "100"))
        except (TypeError, ValueError):
            limit = 100
        limit = max(1, min(limit, 200))
        return Response(AuditLogSerializer(queryset[:limit], many=True).data)


class WorkspaceAlertListView(APIView):
    """List workspace alerts. Use ``?status=open|resolved|all``."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = Alert.objects.filter(workspace=membership.workspace)
        status_filter = (request.query_params.get("status") or "open").strip().lower()
        if status_filter == "open":
            queryset = queryset.filter(is_resolved=False)
        elif status_filter == "resolved":
            queryset = queryset.filter(is_resolved=True)
        elif status_filter != "all":
            raise DRFValidationError({"status": "Status must be open, resolved or all."})
        return Response(AlertSerializer(queryset[:200], many=True).data)


class WorkspaceAlertResolveView(APIView):
    """Mark one workspace alert as resolved."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        alert = Alert.objects.filter(
            workspace=membership.workspace, pk=alert_id
        ).first()
        if alert is None:
            raise NotFound("Alert not found.")
        alert = resolve_alert(alert=alert)
        return Response(AlertSerializer(alert).data)


class WorkspaceNotificationSettingsView(APIView):
    """Read or update alert email and webhook delivery settings."""

    permission_classes = [IsAuthenticated]

    def _get_settings(self, workspace):
        notification_settings, _ = WorkspaceNotificationSettings.objects.get_or_create(
            workspace=workspace
        )
        return notification_settings

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        notification_settings = self._get_settings(membership.workspace)
        return Response(NotificationSettingsSerializer(notification_settings).data)

    def patch(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = NotificationSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            notification_settings = update_notification_settings(
                workspace=membership.workspace,
                email_enabled=data.get("email_enabled"),
                webhook_url=data.get("webhook_url"),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise DRFValidationError(exc.message_dict) from exc
            raise DRFValidationError({"detail": exc.messages}) from exc
        return Response(NotificationSettingsSerializer(notification_settings).data)
