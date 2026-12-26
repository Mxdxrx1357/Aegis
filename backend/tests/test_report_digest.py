from django.test import TestCase

from apps.accounts.models import User
from apps.reporting.services import build_report_csv
from apps.workspaces.services import create_workspace


class ReportDigestTests(TestCase):
    def test_digest_csv_has_metrics(self):
        owner = User.objects.create_user(email="owner@example.com")
        workspace = create_workspace(name="Desk", owner=owner)
        text = build_report_csv(workspace, "digest")
        self.assertIn("open_alerts", text)
        self.assertIn("active_paper_links", text)
