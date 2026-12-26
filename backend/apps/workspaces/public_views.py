"""Public read-only views that do not need login."""

import hashlib

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import ShareLink


@api_view(["GET"])
@permission_classes([AllowAny])
def public_share_link(request, token):
    """Read-only public view for a share link. No login required."""
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    link = (
        ShareLink.objects.select_related("workspace")
        .filter(token_hash=digest, revoked_at__isnull=True)
        .first()
    )
    if link is None:
        raise NotFound("Shared report not found.")
    if link.expires_at <= timezone.now():
        return Response(
            {"detail": "This share link has expired."},
            status=status.HTTP_410_GONE,
        )
    if link.backtest_run_id:
        from apps.backtesting.models import BacktestRun
        from apps.backtesting.serializers import BacktestRunDetailSerializer

        run = (
            BacktestRun.objects.filter(
                workspace=link.workspace, pk=link.backtest_run_id
            )
            .select_related("strategy_version__strategy", "instrument")
            .first()
        )
        if run is None:
            raise NotFound("Shared report not found.")
        return Response(
            {
                "kind": "backtest_run",
                "workspace": link.workspace.name,
                "run": BacktestRunDetailSerializer(run).data,
            }
        )
    from apps.reporting.services import build_report_csv

    csv_text = build_report_csv(link.workspace, link.section or "performance")
    return HttpResponse(csv_text, content_type="text/csv")
