from django.urls import path

from .views import (
    ReportExportView,
    ScheduledReportDetailView,
    ScheduledReportListCreateView,
    ScheduledReportRunView,
)

app_name = "reporting"

urlpatterns = [
    path("", ScheduledReportListCreateView.as_view(), name="list-create"),
    path("<uuid:report_id>/", ScheduledReportDetailView.as_view(), name="detail"),
    path("<uuid:report_id>/run/", ScheduledReportRunView.as_view(), name="run"),
    path("export/<str:section>/", ReportExportView.as_view(), name="export"),
]
