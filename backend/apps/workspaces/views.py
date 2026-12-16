from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Membership, Workspace
from .serializers import WorkspaceCreateSerializer, WorkspaceSerializer
from .services import create_workspace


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
