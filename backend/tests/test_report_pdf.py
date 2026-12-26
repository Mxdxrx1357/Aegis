from datetime import date, timedelta

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot
from apps.paper_trading.services import create_account
from apps.workspaces.services import create_workspace


class ReportPdfTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.account = create_account(
            workspace=self.workspace, name="Main", initial_cash="1000", created_by=self.owner
        )
        today = date.today()
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=today - timedelta(days=1),
            cash="1000",
            positions_value="0",
            equity="1000",
        )
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=today,
            cash="1050",
            positions_value="0",
            equity="1050",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def _url(self, section, query=""):
        return f"/api/v1/workspaces/{self.workspace.id}/reports/export/{section}/{query}"

    def test_pdf_export_has_metrics_and_chart(self):
        response = self.client.get(self._url("digest", "?export=pdf"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn(".pdf", response["Content-Disposition"])
        content = response.content
        self.assertTrue(content.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", content)
        self.assertIn(b"Aegis report", content)
        self.assertIn(b"Key metrics", content)
        self.assertIn(b"Equity chart", content)
        self.assertIn(b"Section data", content)

    def test_csv_export_stays_default(self):
        response = self.client.get(self._url("digest"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "text/csv")

    def test_unknown_format_is_rejected(self):
        response = self.client.get(self._url("digest", "?export=docx"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
