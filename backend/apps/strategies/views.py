"""Workspace-scoped API views for strategies and immutable versions.

Every view checks the caller's membership of the workspace in the URL. A
non-member gets 404. Viewers can read; owners, admins and members can create
strategies and versions. Versions have no update or delete endpoints.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workspaces.access import get_membership_or_404, require_write_role

from .models import Strategy, StrategyVersion
from .serializers import (
    StrategyCreateSerializer,
    StrategySerializer,
    StrategyVersionCreateSerializer,
    StrategyVersionSerializer,
)
from .services import add_strategy_version, create_strategy


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


def _get_strategy_or_404(workspace_id, strategy_id) -> Strategy:
    strategy = Strategy.objects.filter(workspace_id=workspace_id, pk=strategy_id).first()
    if strategy is None:
        raise NotFound("Strategy not found.")
    return strategy


class StrategyListCreateView(APIView):
    """List strategies in a workspace and create a new one."""

    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        strategies = Strategy.objects.filter(workspace_id=workspace_id)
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
        version = StrategyVersion.objects.filter(
            strategy_id=strategy_id,
            strategy__workspace_id=workspace_id,
            pk=version_id,
        ).first()
        if version is None:
            raise NotFound("Strategy version not found.")
        return Response(StrategyVersionSerializer(version).data)
