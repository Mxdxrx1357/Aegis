from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import ApiToken
from apps.workspaces.services import create_api_token, create_workspace


class ApiTokenUsageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_token_tracks_requests_and_errors(self):
        token, raw = create_api_token(
            workspace=self.workspace, name="Reader", actor=self.user
        )
        bearer = APIClient()
        ok = bearer.get(
            f"/api/v1/workspaces/{self.workspace.id}/alerts/",
            HTTP_AUTHORIZATION=f"Bearer {raw}",
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK)
        bad = bearer.post(
            f"/api/v1/workspaces/{self.workspace.id}/alerts/",
            {},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {raw}",
        )
        self.assertEqual(bad.status_code, status.HTTP_403_FORBIDDEN)
        token.refresh_from_db()
        self.assertEqual(token.request_count, 2)
        self.assertEqual(token.error_count, 1)

    def test_per_token_rate_limit(self):
        token, raw = create_api_token(
            workspace=self.workspace,
            name="Limited",
            actor=self.user,
            rate_limit_per_minute=1,
        )
        bearer = APIClient()
        url = f"/api/v1/workspaces/{self.workspace.id}/alerts/"
        cache.clear()
        # Freeze time so both requests use the same one-minute bucket.
        with mock.patch(
            "apps.workspaces.middleware.time.time", return_value=1_700_000_010.0
        ):
            first = bearer.get(url, HTTP_AUTHORIZATION=f"Bearer {raw}")
            second = bearer.get(url, HTTP_AUTHORIZATION=f"Bearer {raw}")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_update_rate_limit_via_api(self):
        token, _raw = create_api_token(
            workspace=self.workspace, name="Reader", actor=self.user
        )
        url = reverse(
            "workspace-api-token-update",
            kwargs={"workspace_id": self.workspace.id, "token_id": token.id},
        )
        response = self.client.patch(url, {"rate_limit_per_minute": 10}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["rate_limit_per_minute"], 10)
        token.refresh_from_db()
        self.assertEqual(token.rate_limit_per_minute, 10)
