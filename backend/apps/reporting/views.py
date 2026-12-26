from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workspaces.access import get_membership_or_404, require_write_role

from .models import ScheduledReport
from .serializers import (
    ScheduledReportCreateSerializer,
    ScheduledReportSerializer,
    ScheduledReportUpdateSerializer,
)
from .services import (
    build_report_csv,
    create_scheduled_report,
    delete_scheduled_report,
    export_filename,
    send_scheduled_report,
    update_scheduled_report,
)


def _to_drf_error(exc: DjangoValidationError) -> DRFValidationError:
    if hasattr(exc, "message_dict"):
        return DRFValidationError(exc.message_dict)
    return DRFValidationError({"detail": exc.messages})


class ScheduledReportListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id):
        get_membership_or_404(request.user, workspace_id)
        reports = ScheduledReport.objects.filter(workspace_id=workspace_id)
        return Response(ScheduledReportSerializer(reports, many=True).data)

    def post(self, request, workspace_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        serializer = ScheduledReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = create_scheduled_report(
                workspace=membership.workspace,
                actor=request.user,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(ScheduledReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ScheduledReportDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_report_or_404(self, workspace_id, report_id):
        report = ScheduledReport.objects.filter(
            workspace_id=workspace_id, pk=report_id
        ).first()
        if report is None:
            raise NotFound("Scheduled report not found.")
        return report

    def get(self, request, workspace_id, report_id):
        get_membership_or_404(request.user, workspace_id)
        report = self._get_report_or_404(workspace_id, report_id)
        return Response(ScheduledReportSerializer(report).data)

    def patch(self, request, workspace_id, report_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        report = self._get_report_or_404(workspace_id, report_id)
        serializer = ScheduledReportUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = update_scheduled_report(
                report=report, changes=serializer.validated_data, actor=request.user
            )
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        return Response(ScheduledReportSerializer(report).data)

    def delete(self, request, workspace_id, report_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        report = self._get_report_or_404(workspace_id, report_id)
        delete_scheduled_report(report=report, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ScheduledReportRunView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id, report_id):
        membership = get_membership_or_404(request.user, workspace_id)
        require_write_role(membership)
        report = ScheduledReport.objects.filter(
            workspace_id=workspace_id, pk=report_id
        ).first()
        if report is None:
            raise NotFound("Scheduled report not found.")
        try:
            sent = send_scheduled_report(report)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        except Exception as exc:  # noqa: BLE001 - report the mail error clearly.
            return Response(
                {"detail": f"Could not send report: {exc}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if not sent:
            return Response(
                {"detail": "No recipients are configured for this report."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(ScheduledReportSerializer(report).data)


class ReportExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workspace_id, section):
        membership = get_membership_or_404(request.user, workspace_id)
        if section not in ("performance", "trades", "alerts", "digest"):
            raise NotFound("Report section not found.")
        export_format = (request.query_params.get("export") or "csv").lower()
        if export_format not in ("csv", "json"):
            raise DRFValidationError(
                {"export": "Report format must be csv or json."}
            )
        try:
            text = build_report_csv(membership.workspace, section)
        except DjangoValidationError as exc:
            raise _to_drf_error(exc) from exc
        if export_format == "json":
            import csv as _csv
            import io as _io
            import json as _json

            reader = _csv.reader(_io.StringIO(text))
            rows = list(reader)
            header = rows[0] if rows else []
            data = [dict(zip(header, row)) for row in rows[1:]]
            response = HttpResponse(
                _json.dumps(data), content_type="application/json"
            )
            filename = export_filename(membership.workspace, section).rsplit(".", 1)[0]
            response["Content-Disposition"] = (
                f'attachment; filename="{filename}.json"'
            )
            return response
        response = HttpResponse(text, content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="{export_filename(membership.workspace, section)}"'
        )
        return response
