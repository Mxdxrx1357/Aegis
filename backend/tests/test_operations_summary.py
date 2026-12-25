"""Focused tests for the operations summary endpoint."""

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Alert, ServiceHeartbeat
from apps.workspaces.services import create_workspace, raise_alert


class OperationsSummaryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password="x")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def url(self):
        return reverse("workspaces:workspace-operations", kwargs={"workspace_id": self.workspace.id})

    def test_summary_returns_open_alerts_heartbeats_usage(self):
        raise_alert(
            workspace=self.workspace,
            kind=Alert.Kind.LINK_FAILURE,
            summary="boom",
            detail="x",
        )
        ServiceHeartbeat.objects.create(service=ServiceHeartbeat.Service.CELERY_WORKER_BEAT, last_seen=__import__("django.utils.timezone", fromlist=["now"]).now())
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["open_alerts"], 1)
        self.assertEqual(len(response.data["heartbeats"]), 1)
        self.assertIn("usage", response.data)

    def test_summary_requires_auth(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(self.url())
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))