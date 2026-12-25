"""Focused tests for per-token API rate limiting."""

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.services import create_api_token, create_workspace


class ApiTokenRateLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password="x")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.token, self.raw = create_api_token(workspace=self.workspace, name="Reader", actor=self.user)
        self.url = f"/api/v1/workspaces/{self.workspace.id}/alerts/"

    @override_settings(API_TOKEN_RATE_LIMIT_PER_MINUTE=1)
    def test_second_request_is_rate_limited(self):
        first = APIClient().get(self.url, HTTP_AUTHORIZATION=f"Bearer {self.raw}")
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        second = APIClient().get(self.url, HTTP_AUTHORIZATION=f"Bearer {self.raw}")
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)