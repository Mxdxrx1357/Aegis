"""Workspace-scoped API views for strategies and immutable versions.

Every view checks the caller's membership of the workspace in the URL. A
non-member gets 404. Viewers can read; owners, admins and members can create
strategies and versions. Versions have no update or delete endpoints.
"""

import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workspaces.access import get_membership_or_404, require_write_role
from apps.workspaces.services import record_audit_event

from .models import SandboxRunRecord, Strategy, StrategyVersion
from .templates import list_templates
from .runner import (
    StrategyConcurrencyError,
    StrategyInputError,
    StrategyOutputError,
    StrategyRunner,
    StrategySandboxError,
    run_strategy_version,
)
from .runner_service import configured_runner, runner_health
from .serializers import (
    StrategyCreateSerializer,
    StrategyFromTemplateSerializer,
    StrategySerializer,
    StrategyTemplateSerializer,
    StrategyRunRecordSerializer,
    StrategyRunSerializer,
    StrategySerializer,
    StrategyVersionCreateSerializer,
    StrategyVersionSerializer,
)
from .state import reset_state, state_snapshot
from .services import (
    add_strategy_version,
    clone_strategy_from_template,
    approve_version_live_approval,
    build_version_diff,
    create_strategy,
    reject_version_live_approval,
    request_version_live_approval,
    require_live_version_approval,
    rollback_strategy_version,
    version_rollback_impact,
    share_strategy,
    version_parameter_schema,
)

logger = logging.getLogger(__name__)


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


def _get_strategy_or_404(workspace_id, strategy_id) -> Strategy:
    strategy = Strategy.objects.filter(workspace_id=workspace_id, pk=strategy_id).first()
    if strategy is None:
        raise NotFound("Strategy not found.")
    return strategy


def _get_version_or_404(workspace_id, strategy_id, version_id) -> StrategyVersion:
    version = StrategyVersion.objects.filter(
        strategy_id=strategy_id,
        strategy__workspace_id=workspace_id,
        pk=version_id,
    ).first()
    if version is None:
        raise NotFound("Strategy version not found.")
    return version


def get_runner() -> StrategyRunner:
    """Return the runner for the run endpoint. Tests patch this function."""
    return configured_runner()


class RunnerHealthView(APIView):
    """Return sandbox runner mode, reachability and recent run counts."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        return Response(runner_health(membership.workspace))


class StrategyListCreateView(APIView):
    """List strategies in a workspace and create a new one."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        strategies = Strategy.objects.filter(workspace_id=workspace_id).select_related("created_by")
        return Response(StrategySerializer(strategies, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = StrategyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            strategy = create_strategy(
                workspace=membership.workspace,
                name=data["name"],
                description=data.get("description", ""),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategySerializer(strategy).data, status=status.HTTP_201_CREATED)


class StrategyCodeCheckView(APIView):
    """Check strategy code syntax and blocked imports without saving or running."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        code = request.data.get("code", "")
        if not isinstance(code, str):
            raise DRFValidationError({"code": "Code must be a string."})
        from .validation import check_strategy_code

        return Response(check_strategy_code(code))


class StrategyDetailView(APIView):
    """Return one strategy from the workspace."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id):
        get_membership_or_404(request.user, workspace_id)
        strategy = _get_strategy_or_404(workspace_id, strategy_id)
        return Response(StrategySerializer(strategy).data)


class StrategyVersionListCreateView(APIView):
    """List a strategy's versions (newest first) and add a new version."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id):
        get_membership_or_404(request.user, workspace_id)
        strategy = _get_strategy_or_404(workspace_id, strategy_id)
        return Response(StrategyVersionSerializer(strategy.versions.all(), many=True).data)

    def post(self, request, workspace_id, strategy_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        strategy = _get_strategy_or_404(workspace_id, strategy_id)
        serializer = StrategyVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            version = add_strategy_version(
                strategy=strategy,
                code=data["code"],
                parameters=data.get("parameters"),
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(
            StrategyVersionSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )


class StrategyVersionDetailView(APIView):
    """Return one immutable strategy version."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        return Response(StrategyVersionSerializer(version).data)


class StrategyVersionParameterSchemaView(APIView):
    """Return typed parameter names and defaults for one strategy version."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        return Response(version_parameter_schema(version))


class StrategyVersionRunView(APIView):
    """Run one strategy version through the runner and return its signals.

    Owners, admins and members can run. A viewer gets 403. Invalid input is
    a 400; sandbox and output failures are a 502 with a generic message.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        serializer = StrategyRunSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = run_strategy_version(
                version=version,
                prices=data["prices"],
                parameters=data.get("parameters"),
                runner=get_runner(),
                trigger="api",
            )
        except StrategyInputError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except StrategyConcurrencyError as exc:
            return Response(
                {"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        except (StrategyOutputError, StrategySandboxError) as exc:
            logger.warning("Strategy run failed for %s: %s", version, exc)
            return Response(
                {"detail": "The strategy sandbox failed."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"signals": result.signals})


class StrategyVersionRunListView(APIView):
    """List recent sandbox runs recorded for one strategy version.

    Any member of the workspace, viewers included, can read run history.
    The list is newest first and holds at most 100 runs.
    """

    permission_classes = [IsAuthenticated]
    default_limit = 25
    max_limit = 100

    def get(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        try:
            limit = int(request.query_params.get("limit", self.default_limit))
        except (TypeError, ValueError):
            limit = self.default_limit
        limit = max(1, min(limit, self.max_limit))
        records = SandboxRunRecord.objects.filter(
            workspace_id=membership.workspace_id,
            strategy_version_id=version.id,
        ).order_by("-started_at", "-id")[:limit]
        return Response(StrategyRunRecordSerializer(records, many=True).data)


class StrategyVersionStateView(APIView):
    """Read or reset the state one strategy version saved across runs.

    Any workspace member, viewers included, can read the state. Reset needs a
    write role, clears the state in a new revision and is audited.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        return Response(state_snapshot(version.pk))

    def delete(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        had_state = reset_state(version.pk)
        record_audit_event(
            workspace=membership.workspace,
            action="strategy_state.reset",
            actor=request.user,
            target_type="strategy_version",
            target_id=str(version.pk),
            metadata={
                "strategy_id": str(version.strategy_id),
                "had_state": had_state,
            },
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StrategyVersionDiffView(APIView):
    """Return a unified diff between one version and a comparison version."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        strategy = _get_strategy_or_404(workspace_id, strategy_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        against_param = (request.query_params.get("against") or "").strip()
        base = None
        if against_param:
            if against_param.isdigit():
                base = strategy.versions.filter(version=int(against_param)).first()
            else:
                base = strategy.versions.filter(pk=against_param).first()
            if base is None:
                raise NotFound("Comparison version not found.")
        else:
            base = strategy.versions.filter(version__lt=version.version).order_by("-version").first()
        return Response(build_version_diff(version, base))


class StrategyVersionRollbackView(APIView):
    """Create a new version that restores an older version's code and params."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        return Response(version_rollback_impact(version))

    def post(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        strategy = _get_strategy_or_404(workspace_id, strategy_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        new_version = rollback_strategy_version(version, created_by=request.user)
        return Response(StrategyVersionSerializer(new_version).data, status=status.HTTP_201_CREATED)


class StrategyVersionLiveApprovalRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        try:
            request_version_live_approval(version, actor=request.user)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategyVersionSerializer(version).data)


class StrategyVersionLiveApprovalApproveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        if membership.role not in {"owner", "admin"}:
            raise PermissionDenied("Only a workspace owner or admin can approve live trading.")
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        confirm_review = bool(request.data.get("confirm_review", False))
        try:
            approve_version_live_approval(
                version, actor=request.user, confirm_review=confirm_review
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategyVersionSerializer(version).data)


class StrategyVersionLiveApprovalRejectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, strategy_id, version_id):
        membership = get_membership_or_404(request.user, workspace_id)
        if membership.role not in {"owner", "admin"}:
            raise PermissionDenied("Only a workspace owner or admin can reject live trading.")
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        reason = request.data.get("reason", "")
        try:
            reject_version_live_approval(version, actor=request.user, reason=reason)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategyVersionSerializer(version).data)

from django.http import StreamingHttpResponse

from .stream import version_approval_stream_events


class StrategyVersionLiveApprovalStreamView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, strategy_id, version_id):
        get_membership_or_404(request.user, workspace_id)
        version = _get_version_or_404(workspace_id, strategy_id, version_id)
        max_events = 0
        try:
            max_events = int(request.query_params.get("max_events", "0"))
        except (TypeError, ValueError):
            max_events = 0
        max_events = max(0, min(max_events, 100))
        response = StreamingHttpResponse(
            version_approval_stream_events(version, max_events=max_events),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


class StrategyTemplateListView(APIView):
    """List the built-in strategy templates."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(StrategyTemplateSerializer(list_templates(), many=True).data)


class StrategyShareView(APIView):
    """Share (clone) a strategy from this workspace into another workspace."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, strategy_id):
        source_membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(source_membership)
        target_workspace_id = request.data.get("target_workspace_id")
        if not target_workspace_id:
            raise DRFValidationError(
                {"target_workspace_id": "This field is required."}
            )
        target_membership = get_membership_or_404(request.user, target_workspace_id)
        require_write_role(target_membership)
        try:
            strategy = share_strategy(
                source_workspace=source_membership.workspace,
                strategy_id=strategy_id,
                target_workspace=target_membership.workspace,
                actor=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategySerializer(strategy).data, status=status.HTTP_201_CREATED)


class StrategyFromTemplateView(APIView):
    """Create a strategy in a workspace from a built-in template."""

    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = StrategyFromTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            strategy = clone_strategy_from_template(
                workspace=membership.workspace,
                template_id=data["template_id"],
                name=data["name"],
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(StrategySerializer(strategy).data, status=status.HTTP_201_CREATED)
