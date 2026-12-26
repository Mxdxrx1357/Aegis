from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.services import create_workspace


class AnomaliesTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def test_anomalies_empty_by_default(self):
        response = self.client.get(
            f"/api/v1/workspaces/{self.workspace.id}/anomalies/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["anomalies"], [])