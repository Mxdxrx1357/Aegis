import csv
import io
import json
import secrets
import uuid
from datetime import datetime, time, timedelta
from django.conf import settings
from django.http import HttpResponseNotAllowed
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.utils.dateparse import parse_date, parse_datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError as DRFValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .access import (
    MANAGE_BILLING,
    MANAGE_SECRETS,
    MANAGE_SSO,
    MANAGE_TOKENS,
    ROLE_CAPABILITIES,
    get_membership_or_404,
    require_capability,
    require_write_role,
    role_capabilities,
)
from .billing import (
    create_checkout_session,
    create_portal_session,
    get_billing,
    handle_webhook_event,
    verify_webhook_signature,
)
from .secrets import encrypt_secret
from apps.accounts.models import User

from .models import (
    Alert,
    AlertDelivery,
    ApiToken,
    AuditLog,
    Comment,
    Membership,
    ShareLink,
    Workspace,
    WorkspaceInvitation,
    WorkspaceNotificationSettings,
    WorkspaceSSOSettings,
    WorkspaceUsage,
)
from .serializers import (
    AlertAssignSerializer,
    AlertDeliverySerializer,
    AlertSerializer,
    AlertSnoozeSerializer,
    ApiTokenCreateSerializer,
    ApiTokenSerializer,
    ApiTokenUpdateSerializer,
    AuditLogSerializer,
    CommentCreateSerializer,
    CommentSerializer,
    NotificationSettingsSerializer,
    NotificationSettingsUpdateSerializer,
    ShareLinkCreateSerializer,
    ShareLinkSerializer,
    WorkspaceCreateSerializer,
    WorkspaceInvitationAcceptSerializer,
    WorkspaceInvitationCreateSerializer,
    WorkspaceInvitationSerializer,
    WorkspaceMemberRoleSerializer,
    WorkspaceMemberSerializer,
    WorkspaceSerializer,
)
from .services import (
    acknowledge_alert,
    assign_alert,
    create_api_token,
    evaluate_secret_rotation,
    rotate_workspace_secrets,
    accept_workspace_invitation,
    create_workspace,
    create_workspace_invitation,
    hash_share_token,
    lookup_workspace_invitation,
    record_audit_event,
    remove_workspace_member,
    revoke_workspace_invitation,
    update_workspace_member_role,
    resolve_alert,
    revoke_api_token,
    service_health,
    snooze_alert,
    test_alert_delivery,
    update_api_token_expiry,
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
        token = getattr(request, "api_token", None)
        if token is not None:
            workspaces = workspaces.filter(pk=token.workspace_id)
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


def _require_workspace_admin(membership) -> None:
    if membership.role not in {Membership.Role.OWNER, Membership.Role.ADMIN}:
        raise PermissionDenied("Only a workspace owner or admin can manage members.")


class WorkspaceMemberListView(APIView):
    """List members of one workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        members = Membership.objects.filter(
            workspace=membership.workspace
        ).select_related("user").order_by("created_at", "id")
        return Response(WorkspaceMemberSerializer(members, many=True).data)


class WorkspaceMemberDetailView(APIView):
    """Change a member role or remove a member."""

    permission_classes = [IsAuthenticated]

    def _get_member(self, workspace, membership_id):
        member = Membership.objects.select_related("user", "workspace").filter(
            workspace=workspace, pk=membership_id
        ).first()
        if member is None:
            raise NotFound("Workspace member not found.")
        return member

    def patch(self, request, workspace_id, membership_id):
        membership = get_membership_or_404(request.user, workspace_id)
        _require_workspace_admin(membership)
        member = self._get_member(membership.workspace, membership_id)
        serializer = WorkspaceMemberRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        if membership.role != Membership.Role.OWNER and (
            member.role == Membership.Role.OWNER or role == Membership.Role.OWNER
        ):
            raise PermissionDenied("Only an owner can manage owner roles.")
        try:
            member = update_workspace_member_role(
                membership=member, role=role, actor=request.user
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(WorkspaceMemberSerializer(member).data)

    def delete(self, request, workspace_id, membership_id):
        membership = get_membership_or_404(request.user, workspace_id)
        _require_workspace_admin(membership)
        member = self._get_member(membership.workspace, membership_id)
        if membership.role != Membership.Role.OWNER and member.role == Membership.Role.OWNER:
            raise PermissionDenied("Only an owner can remove an owner.")
        try:
            remove_workspace_member(membership=member, actor=request.user)
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkspaceInvitationListCreateView(APIView):
    """List pending invitations or invite a new member by email."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        invitations = WorkspaceInvitation.objects.filter(
            workspace=membership.workspace, accepted_at__isnull=True
        ).select_related("invited_by")
        return Response(WorkspaceInvitationSerializer(invitations, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        _require_workspace_admin(membership)
        serializer = WorkspaceInvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if (
            data["role"] == Membership.Role.OWNER
            and membership.role != Membership.Role.OWNER
        ):
            raise PermissionDenied("Only an owner can invite another owner.")
        try:
            invitation = create_workspace_invitation(
                workspace=membership.workspace,
                email=data["email"],
                role=data.get("role", Membership.Role.MEMBER),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(
            WorkspaceInvitationSerializer(invitation).data,
            status=status.HTTP_201_CREATED,
        )


class WorkspaceInvitationRevokeView(APIView):
    """Revoke a pending workspace invitation."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, workspace_id, invitation_id):
        membership = get_membership_or_404(request.user, workspace_id)
        _require_workspace_admin(membership)
        invitation = WorkspaceInvitation.objects.filter(
            workspace=membership.workspace, pk=invitation_id
        ).first()
        if invitation is None:
            raise NotFound("Workspace invitation not found.")
        try:
            revoke_workspace_invitation(invitation=invitation, actor=request.user)
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkspaceInvitationLookupView(APIView):
    """Public lookup of an invitation by its email token."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        token = request.query_params.get("token") or ""
        try:
            payload = lookup_workspace_invitation(token=token)
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(payload)


class WorkspaceInvitationAcceptView(APIView):
    """Accept an invitation as the signed-in invited user."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = WorkspaceInvitationAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            workspace, membership, created = accept_workspace_invitation(
                token=serializer.validated_data["token"],
                user=request.user,
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(
            {
                "workspace": {
                    "id": str(workspace.id),
                    "name": workspace.name,
                    "slug": workspace.slug,
                },
                "membership": WorkspaceMemberSerializer(membership).data,
                "joined": created,
            }
        )




def _parse_audit_boundary(value, *, end_of_day=False):
    value = (value or "").strip()
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed is None:
        parsed_date = parse_date(value)
        if parsed_date is None:
            raise DRFValidationError({"detail": f"Invalid date value: {value}"})
        if end_of_day:
            parsed = datetime.combine(parsed_date, time.max.replace(microsecond=999999))
        else:
            parsed = datetime.combine(parsed_date, time.min)
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


def _filtered_audit_queryset(workspace, request):
    queryset = AuditLog.objects.filter(workspace=workspace).select_related("actor")
    action = (request.query_params.get("action") or "").strip()
    if action:
        queryset = queryset.filter(action=action)
    target_type = (request.query_params.get("target_type") or "").strip()
    if target_type:
        queryset = queryset.filter(target_type=target_type)
    actor = (request.query_params.get("actor") or "").strip()
    if actor:
        queryset = queryset.filter(actor__email__icontains=actor)
    search = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
    if search:
        from django.db.models import Q, TextField
        from django.db.models.functions import Cast

        queryset = queryset.annotate(
            _metadata_text=Cast("metadata", output_field=TextField())
        )
        queryset = queryset.filter(
            Q(action__icontains=search)
            | Q(actor__email__icontains=search)
            | Q(target_type__icontains=search)
            | Q(target_id__icontains=search)
            | Q(_metadata_text__icontains=search)
        )
    start = _parse_audit_boundary(
        request.query_params.get("start") or request.query_params.get("from")
    )
    end = _parse_audit_boundary(
        request.query_params.get("end") or request.query_params.get("to"),
        end_of_day=True,
    )
    if start is not None:
        queryset = queryset.filter(created_at__gte=start)
    if end is not None:
        queryset = queryset.filter(created_at__lte=end)
    return queryset


class WorkspaceAuditListView(APIView):
    """List recent audit events for one workspace, newest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        try:
            queryset = _filtered_audit_queryset(membership.workspace, request)
        except DRFValidationError:
            raise
        try:
            limit = int(request.query_params.get("limit", "100"))
        except (TypeError, ValueError):
            limit = 100
        limit = max(1, min(limit, 200))
        return Response(AuditLogSerializer(queryset[:limit], many=True).data)


class WorkspaceAuditExportView(APIView):
    """Download workspace audit events as CSV (default) or JSON.

    Use ``?format=json`` for newline-delimited JSON. Each row is one JSON
    object, so large exports stream without loading the whole query.
    """

    # We use ?format= ourselves, so bypass DRF content negotiation.
    format_kwarg = None

    def perform_content_negotiation(self, request, force=False):
        from rest_framework.renderers import JSONRenderer

        return JSONRenderer(), "application/json"

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        queryset = _filtered_audit_queryset(membership.workspace, request)
        export_format = (request.query_params.get("format") or "csv").strip().lower()
        if export_format == "json":
            return self._json_response(queryset, workspace_id)
        if export_format != "csv":
            raise DRFValidationError({"format": "Format must be csv or json."})

        def rows():
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(
                ["created_at", "action", "actor", "target_type", "target_id", "metadata"]
            )
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
            for entry in queryset.iterator(chunk_size=500):
                writer.writerow(
                    [
                        entry.created_at.isoformat(),
                        entry.action,
                        entry.actor.email if entry.actor_id else "",
                        entry.target_type,
                        entry.target_id,
                        json.dumps(entry.metadata or {}),
                    ]
                )
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)

        response = StreamingHttpResponse(rows(), content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="audit-{workspace_id}.csv"'
        )
        return response

    def _json_response(self, queryset, workspace_id):
        def rows():
            for entry in queryset.iterator(chunk_size=500):
                yield json.dumps(
                    {
                        "created_at": entry.created_at.isoformat(),
                        "action": entry.action,
                        "actor": entry.actor.email if entry.actor_id else "",
                        "target_type": entry.target_type,
                        "target_id": entry.target_id,
                        "metadata": entry.metadata or {},
                    }
                ) + "\n"

        response = StreamingHttpResponse(rows(), content_type="application/x-ndjson")
        response["Content-Disposition"] = (
            f'attachment; filename="audit-{workspace_id}.jsonl"'
        )
        return response


def _read_alert_ids(user, alerts) -> set[str]:
    from .models import AlertRead

    alert_ids = [alert.id for alert in alerts if getattr(alert, "id", None)]
    if not alert_ids:
        return set()
    return {
        str(alert_id)
        for alert_id in AlertRead.objects.filter(
            user=user, alert_id__in=alert_ids
        ).values_list("alert_id", flat=True)
    }


def _serialize_alerts(user, alerts) -> list[dict]:
    read_ids = _read_alert_ids(user, alerts)
    return AlertSerializer(alerts, many=True, context={"read_alert_ids": read_ids}).data


class WorkspaceAlertListView(APIView):
    """List workspace alerts. Use ``?status=open|resolved|all|unread``."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = Alert.objects.filter(workspace=membership.workspace)
        status_filter = (request.query_params.get("status") or "open").strip().lower()
        if status_filter == "open":
            queryset = queryset.filter(is_resolved=False)
        elif status_filter == "resolved":
            queryset = queryset.filter(is_resolved=True)
        elif status_filter == "unread":
            from .models import AlertRead

            read_ids = AlertRead.objects.filter(user=request.user).values_list(
                "alert_id", flat=True
            )
            queryset = queryset.exclude(id__in=read_ids)
        elif status_filter != "all":
            raise DRFValidationError(
                {"status": "Status must be open, resolved, unread or all."}
            )
        alerts = list(queryset[:200])
        return Response(_serialize_alerts(request.user, alerts))


class WorkspaceAlertInboxView(APIView):
    """Return the caller's unread alert count and recent alerts with read state."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        from .models import AlertRead

        queryset = Alert.objects.filter(workspace=membership.workspace)
        read_ids = set(
            str(alert_id)
            for alert_id in AlertRead.objects.filter(user=request.user).values_list(
                "alert_id", flat=True
            )
        )
        unread_count = queryset.filter(is_resolved=False).exclude(
            id__in=read_ids
        ).count()
        alerts = list(queryset[:200])
        return Response(
            {
                "unread_count": unread_count,
                "alerts": AlertSerializer(
                    alerts,
                    many=True,
                    context={"read_alert_ids": read_ids},
                ).data,
            }
        )


class WorkspaceAlertReadView(APIView):
    """Mark one alert as read for the current user."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        alert = _get_alert_or_404(membership.workspace, alert_id)
        from .models import AlertRead

        AlertRead.objects.get_or_create(alert=alert, user=request.user)
        return Response(
            AlertSerializer(
                alert, context={"read_alert_ids": {str(alert.id)}}
            ).data
        )


class WorkspaceAlertReadAllView(APIView):
    """Mark all workspace alerts as read for the current user."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        from .models import AlertRead

        alerts = list(Alert.objects.filter(workspace=membership.workspace)[:500])
        existing = set(
            AlertRead.objects.filter(user=request.user, alert__in=alerts)
            .values_list("alert_id", flat=True)
        )
        AlertRead.objects.bulk_create(
            [
                AlertRead(alert=alert, user=request.user)
                for alert in alerts
                if alert.id not in existing
            ],
            ignore_conflicts=True,
        )
        return Response({"marked": len(alerts), "unread_count": 0})


def _get_alert_or_404(workspace, alert_id):
    alert = Alert.objects.select_related(
        "workspace", "acknowledged_by", "assigned_to"
    ).filter(workspace=workspace, pk=alert_id).first()
    if alert is None:
        raise NotFound("Alert not found.")
    return alert


class WorkspaceAlertResolveView(APIView):
    """Mark one workspace alert as resolved."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        alert = _get_alert_or_404(membership.workspace, alert_id)
        alert = resolve_alert(alert=alert)
        return Response(AlertSerializer(alert).data)


class WorkspaceAlertAcknowledgeView(APIView):
    """Acknowledge one open alert so escalation stops."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        alert = _get_alert_or_404(membership.workspace, alert_id)
        try:
            alert = acknowledge_alert(alert=alert, actor=request.user)
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.message_dict) from exc
        return Response(AlertSerializer(alert).data)


class WorkspaceAlertSnoozeView(APIView):
    """Snooze one open alert until a chosen time."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        alert = _get_alert_or_404(membership.workspace, alert_id)
        serializer = AlertSnoozeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            alert = snooze_alert(
                alert=alert,
                until=serializer.validated_data["snoozed_until"],
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.message_dict) from exc
        return Response(AlertSerializer(alert).data)


class WorkspaceAlertAssignView(APIView):
    """Assign an alert to a workspace member or clear the assignment."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, alert_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        alert = _get_alert_or_404(membership.workspace, alert_id)
        serializer = AlertAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_id = serializer.validated_data.get("assigned_to")
        user = None
        if user_id is not None:
            user = User.objects.filter(pk=user_id).first()
            if user is None:
                raise DRFValidationError({"assigned_to": "User not found."})
        try:
            alert = assign_alert(alert=alert, user=user, actor=request.user)
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.message_dict) from exc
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
        allowed = {
            "email_enabled",
            "webhook_url",
            "telegram_chat_id",
            "quiet_hours_start",
            "quiet_hours_end",
            "email_min_severity",
            "webhook_min_severity",
            "escalation_minutes",
            "webhook_format",
        }
        changes = {key: value for key, value in data.items() if key in allowed}
        try:
            notification_settings = update_notification_settings(
                workspace=membership.workspace,
                actor=request.user,
                **changes,
            )
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise DRFValidationError(exc.message_dict) from exc
            raise DRFValidationError({"detail": exc.messages}) from exc
        return Response(NotificationSettingsSerializer(notification_settings).data)


class WorkspaceAlertDeliveryListView(APIView):
    """List alert delivery attempts. Use ``?status=attention|failed|...|all``."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        queryset = AlertDelivery.objects.filter(
            alert__workspace=membership.workspace
        ).select_related("alert")
        status_filter = (request.query_params.get("status") or "attention").lower()
        if status_filter == "attention":
            queryset = queryset.filter(
                status__in=[
                    AlertDelivery.Status.FAILED,
                    AlertDelivery.Status.RETRYING,
                    AlertDelivery.Status.DEFERRED,
                ]
            )
        elif status_filter == "all":
            pass
        elif status_filter in AlertDelivery.Status.values:
            queryset = queryset.filter(status=status_filter)
        else:
            raise DRFValidationError(
                {
                    "status": "Status must be attention, all, pending, sent, retrying, deferred or failed."
                }
            )
        return Response(
            AlertDeliverySerializer(queryset[:200], many=True).data
        )


class WorkspaceNotificationTestView(APIView):
    """Send a test alert through every enabled alert channel."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        try:
            deliveries = test_alert_delivery(
                workspace=membership.workspace, actor=request.user
            )
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise DRFValidationError(exc.message_dict) from exc
            raise DRFValidationError({"detail": exc.messages}) from exc
        return Response(
            {"deliveries": AlertDeliverySerializer(deliveries, many=True).data},
            status=status.HTTP_200_OK,
        )


class WorkspaceSystemHealthView(APIView):
    """Return background service heartbeats and queue backlog health."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        return Response(service_health())


class ApiTokenListCreateView(APIView):
    """List active and revoked workspace API tokens and create a new one."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        tokens = ApiToken.objects.filter(workspace_id=workspace_id).select_related(
            "created_by"
        )
        return Response(ApiTokenSerializer(tokens, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_TOKENS)
        serializer = ApiTokenCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token, raw = create_api_token(
                workspace=membership.workspace,
                name=serializer.validated_data["name"],
                scopes=serializer.validated_data.get("scopes"),
                expires_at=serializer.validated_data.get("expires_at"),
                rate_limit_per_minute=serializer.validated_data.get("rate_limit_per_minute"),
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.message_dict) from exc
        payload = ApiTokenSerializer(token).data
        payload["token"] = raw
        return Response(payload, status=status.HTTP_201_CREATED)


class ApiTokenRevokeView(APIView):
    """Revoke one workspace API token."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, token_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_TOKENS)
        token = ApiToken.objects.filter(workspace_id=workspace_id, pk=token_id).first()
        if token is None:
            raise NotFound("API token not found.")
        token = revoke_api_token(token=token, actor=request.user)
        return Response(ApiTokenSerializer(token).data)


class ApiTokenUpdateView(APIView):
    """Set or clear the expiry time of one workspace API token."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, workspace_id, token_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_TOKENS)
        token = ApiToken.objects.filter(workspace_id=workspace_id, pk=token_id).first()
        if token is None:
            raise NotFound("API token not found.")
        serializer = ApiTokenUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            if "expires_at" in serializer.validated_data:
                token = update_api_token_expiry(
                    token=token,
                    expires_at=serializer.validated_data["expires_at"],
                    actor=request.user,
                )
            if "rate_limit_per_minute" in serializer.validated_data:
                if token.revoked_at is not None:
                    raise DjangoValidationError(
                        {"detail": "A revoked token cannot be changed."}
                    )
                token.rate_limit_per_minute = serializer.validated_data[
                    "rate_limit_per_minute"
                ]
                token.save(update_fields=["rate_limit_per_minute", "updated_at"])
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(ApiTokenSerializer(token).data)


class WorkspaceSSOSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    def _payload(self, settings_row):
        return {
            "provider": settings_row.provider,
            "domain": settings_row.domain,
            "client_id": settings_row.client_id,
            "tenant_id": settings_row.tenant_id,
            "issuer": settings_row.issuer,
            "has_client_secret": bool(settings_row.client_secret),
        }

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        settings_row, _ = WorkspaceSSOSettings.objects.get_or_create(workspace=membership.workspace)
        return Response(self._payload(settings_row))

    def patch(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_SSO)
        settings_row, _ = WorkspaceSSOSettings.objects.get_or_create(workspace=membership.workspace)
        if "provider" in request.data:
            provider = str(request.data.get("provider") or "none").strip().lower()
            if provider not in WorkspaceSSOSettings.Provider.values:
                raise DRFValidationError(
                    {"provider": "Provider must be one of: " + ", ".join(WorkspaceSSOSettings.Provider.values) + "."}
                )
            settings_row.provider = provider
        if "domain" in request.data:
            settings_row.domain = str(request.data.get("domain") or "").strip().lower()
        if "tenant_id" in request.data:
            settings_row.tenant_id = str(request.data.get("tenant_id") or "").strip()
        if "issuer" in request.data:
            settings_row.issuer = str(request.data.get("issuer") or "").strip().rstrip("/")
        if "client_secret" in request.data:
            secret = request.data.get("client_secret")
            if secret not in (None, ""):
                settings_row.client_secret = encrypt_secret(str(secret))
            elif request.data.get("clear_client_secret"):
                settings_row.client_secret = ""
        if "client_id" in request.data:
            settings_row.client_id = str(request.data.get("client_id") or "").strip()
        settings_row.updated_by = request.user
        settings_row.save()
        record_audit_event(
            workspace=membership.workspace,
            action="workspace.sso_updated",
            actor=request.user,
            target_type="workspace_sso_settings",
            target_id=str(settings_row.id),
            metadata={
                "provider": settings_row.provider,
                "domain": settings_row.domain,
                "client_id": settings_row.client_id,
                "has_client_secret": bool(settings_row.client_secret),
            },
        )
        return Response(self._payload(settings_row))


class WorkspaceUsageView(APIView):
    """Read or update workspace usage counters and quotas."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        usage, _ = WorkspaceUsage.objects.get_or_create(workspace=membership.workspace)
        return Response(
            {
                "backtests_used": usage.backtests_used,
                "paper_orders_used": usage.paper_orders_used,
                "api_requests_used": usage.api_requests_used,
                "backtests_limit": usage.backtests_limit,
                "paper_orders_limit": usage.paper_orders_limit,
                "api_requests_limit": usage.api_requests_limit,
            }
        )

    def patch(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        usage, _ = WorkspaceUsage.objects.get_or_create(workspace=membership.workspace)
        for field in ("backtests_limit", "paper_orders_limit", "api_requests_limit"):
            if field in request.data:
                value = request.data.get(field)
                if value in (None, ""):
                    setattr(usage, field, None)
                else:
                    try:
                        setattr(usage, field, int(value))
                    except (TypeError, ValueError):
                        raise DRFValidationError({field: "Limit must be a whole number or empty."})
        usage.save()
        return Response(
            {
                "backtests_used": usage.backtests_used,
                "paper_orders_used": usage.paper_orders_used,
                "api_requests_used": usage.api_requests_used,
                "backtests_limit": usage.backtests_limit,
                "paper_orders_limit": usage.paper_orders_limit,
                "api_requests_limit": usage.api_requests_limit,
            }
        )



class WorkspaceSecretRotationView(APIView):
    """Check and rotate workspace secrets in one call."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        count = evaluate_secret_rotation(workspace=membership.workspace)
        return Response({"secrets_needing_rotation": count})

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_SECRETS)
        result = rotate_workspace_secrets(
            workspace=membership.workspace, actor=request.user
        )
        return Response(result)


class WorkspaceBillingView(APIView):
    """Read billing state and start Stripe Checkout or the customer portal."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        billing = get_billing(membership.workspace)
        usage, _ = WorkspaceUsage.objects.get_or_create(workspace=membership.workspace)
        return Response(
            {
                "plan": billing.plan,
                "status": billing.status,
                "stripe_customer_id": billing.stripe_customer_id,
                "stripe_subscription_id": billing.stripe_subscription_id,
                "current_period_end": billing.current_period_end,
                "usage": {
                    "backtests_used": usage.backtests_used,
                    "paper_orders_used": usage.paper_orders_used,
                    "api_requests_used": usage.api_requests_used,
                    "backtests_limit": usage.backtests_limit,
                    "paper_orders_limit": usage.paper_orders_limit,
                    "api_requests_limit": usage.api_requests_limit,
                },
            }
        )

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_capability(membership, MANAGE_BILLING)
        action = str(request.data.get("action") or "checkout").strip().lower()
        frontend_url = str(getattr(settings, "FRONTEND_URL", "") or "").rstrip("/")
        try:
            if action == "portal":
                payload = create_portal_session(
                    workspace=membership.workspace,
                    return_url=f"{frontend_url}/operations",
                )
            else:
                payload = create_checkout_session(
                    workspace=membership.workspace,
                    plan=str(request.data.get("plan") or "").strip().lower(),
                    success_url=f"{frontend_url}/operations",
                    cancel_url=f"{frontend_url}/operations",
                )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "message_dict", {"detail": exc.messages})
            ) from exc
        return Response(payload)


@csrf_exempt
def stripe_webhook(request):
    """Receive and verify Stripe webhook events."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    payload = request.body
    signature = request.META.get("HTTP_STRIPE_SIGNATURE", "")
    secret = str(getattr(settings, "STRIPE_WEBHOOK_SECRET", "") or "")
    if not verify_webhook_signature(payload, signature, secret):
        return HttpResponse(status=400)
    try:
        event = json.loads(payload)
    except (TypeError, ValueError):
        return HttpResponse(status=400)
    handle_webhook_event(event)
    return HttpResponse(status=200)


class WorkspaceRolesView(APIView):
    """Return the caller's role and the capabilities of each workspace role."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(
            {
                "role": membership.role,
                "capabilities": role_capabilities(membership.role),
                "roles": {
                    role: sorted(capabilities)
                    for role, capabilities in ROLE_CAPABILITIES.items()
                },
            }
        )


def _comment_target_exists(workspace, target_type, target_id) -> bool:
    if target_type == Comment.TargetType.BACKTEST_RUN:
        from apps.backtesting.models import BacktestRun

        return BacktestRun.objects.filter(workspace=workspace, pk=target_id).exists()
    from apps.strategies.models import StrategyVersion

    return StrategyVersion.objects.filter(
        strategy__workspace=workspace, pk=target_id
    ).exists()


class CommentListCreateView(APIView):
    """List and add short comments on a strategy version or backtest run."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        target_type = (request.query_params.get("target_type") or "").strip()
        target_id = (request.query_params.get("target_id") or "").strip()
        if target_type not in Comment.TargetType.values:
            raise DRFValidationError({"target_type": "Unknown comment target type."})
        try:
            target_uuid = uuid.UUID(target_id)
        except (ValueError, AttributeError):
            raise DRFValidationError({"target_id": "Enter a valid target id."})
        comments = Comment.objects.filter(
            workspace=membership.workspace,
            target_type=target_type,
            target_id=target_uuid,
        ).select_related("author")[:200]
        return Response(CommentSerializer(comments, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not _comment_target_exists(
            membership.workspace, data["target_type"], data["target_id"]
        ):
            raise NotFound("Comment target not found.")
        comment = Comment.objects.create(
            workspace=membership.workspace,
            author=request.user,
            target_type=data["target_type"],
            target_id=data["target_id"],
            body=data["body"],
        )
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class CommentDeleteView(APIView):
    """Delete one comment. Only the author or a workspace owner/admin may."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, workspace_id, comment_id):
        membership = get_membership_or_404(request.user, workspace_id)
        comment = Comment.objects.filter(
            workspace=membership.workspace, pk=comment_id
        ).first()
        if comment is None:
            raise NotFound("Comment not found.")
        is_manager = membership.role in {Membership.Role.OWNER, Membership.Role.ADMIN}
        if not is_manager and comment.author_id != request.user.id:
            raise PermissionDenied(
                "Only the author or a workspace manager can delete this comment."
            )
        comment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ShareLinkListCreateView(APIView):
    """List active share links and create a new read-only link."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        links = ShareLink.objects.filter(
            workspace=membership.workspace,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        backtest_run_id = (request.query_params.get("backtest_run_id") or "").strip()
        if backtest_run_id:
            try:
                backtest_uuid = uuid.UUID(backtest_run_id)
            except (ValueError, AttributeError):
                raise DRFValidationError(
                    {"backtest_run_id": "Enter a valid backtest run id."}
                )
            links = links.filter(backtest_run_id=backtest_uuid)
        return Response(ShareLinkSerializer(links[:100], many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = ShareLinkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        backtest_run_id = data.get("backtest_run_id")
        if backtest_run_id is not None:
            from apps.backtesting.models import BacktestRun

            if not BacktestRun.objects.filter(
                workspace=membership.workspace, pk=backtest_run_id
            ).exists():
                raise NotFound("Backtest run not found.")
        expires_at = timezone.now() + timedelta(days=data["expires_in_days"])
        raw = secrets.token_urlsafe(24)
        link = ShareLink.objects.create(
            workspace=membership.workspace,
            created_by=request.user,
            token_hash=hash_share_token(raw),
            backtest_run_id=backtest_run_id,
            section=data.get("section", ""),
            expires_at=expires_at,
        )
        record_audit_event(
            workspace=membership.workspace,
            action="share_link.created",
            actor=request.user,
            target_type="share_link",
            target_id=str(link.id),
            metadata={
                "backtest_run_id": str(backtest_run_id) if backtest_run_id else None,
                "section": link.section,
                "expires_at": link.expires_at.isoformat(),
            },
        )
        payload = ShareLinkSerializer(link).data
        payload["token"] = raw
        payload["path"] = f"/api/v1/public/reports/{raw}/"
        return Response(payload, status=status.HTTP_201_CREATED)


class ShareLinkRevokeView(APIView):
    """Revoke one share link."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, workspace_id, link_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        link = ShareLink.objects.filter(
            workspace=membership.workspace, pk=link_id
        ).first()
        if link is None:
            raise NotFound("Share link not found.")
        if link.revoked_at is None:
            link.revoked_at = timezone.now()
            link.save(update_fields=["revoked_at"])
            record_audit_event(
                workspace=membership.workspace,
                action="share_link.revoked",
                actor=request.user,
                target_type="share_link",
                target_id=str(link.id),
                metadata={
                    "backtest_run_id": (
                        str(link.backtest_run_id) if link.backtest_run_id else None
                    ),
                    "section": link.section,
                },
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkspaceResearchView(APIView):
    """Compute research factors and a regime label for a price series."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        prices = request.data.get("prices")
        if not isinstance(prices, list) or len(prices) < 3:
            raise DRFValidationError(
                {"prices": "Provide at least 3 numeric prices."}
            )
        try:
            values = [float(item) for item in prices]
        except (TypeError, ValueError):
            raise DRFValidationError({"prices": "Prices must be numbers."})
        lookback = int(request.data.get("lookback") or 20)
        volatility_window = int(request.data.get("volatility_window") or 20)
        from apps.analytics.factors import (
            mean_reversion_signal,
            momentum,
            realized_volatility,
        )
        from apps.analytics.regimes import (
            autocorrelation,
            classify_regime,
            trend_strength,
        )

        result = {}
        try:
            result["momentum"] = momentum(values, lookback=lookback)
        except ValueError as exc:
            result["momentum"] = None
            result["momentum_error"] = str(exc)
        try:
            returns = [
                (values[i] - values[i - 1]) / values[i - 1]
                for i in range(1, len(values))
            ]
            result["realized_volatility"] = realized_volatility(
                returns, window=volatility_window
            )
        except ValueError as exc:
            result["realized_volatility"] = None
            result["realized_volatility_error"] = str(exc)
        try:
            result["trend_strength"] = trend_strength(values)
        except ValueError as exc:
            result["trend_strength"] = None
            result["trend_strength_error"] = str(exc)
        try:
            returns = [
                (values[i] - values[i - 1]) / values[i - 1]
                for i in range(1, len(values))
            ]
            result["autocorrelation"] = autocorrelation(returns, lag=1)
        except ValueError as exc:
            result["autocorrelation"] = None
            result["autocorrelation_error"] = str(exc)
        try:
            result["mean_reversion_signal"] = mean_reversion_signal(
                values, window=lookback
            )
        except ValueError as exc:
            result["mean_reversion_signal"] = None
            result["mean_reversion_signal_error"] = str(exc)
        try:
            result["regime"] = classify_regime(
                values, volatility_window=volatility_window
            )
        except ValueError as exc:
            result["regime"] = None
            result["regime_error"] = str(exc)
        return Response(result)
