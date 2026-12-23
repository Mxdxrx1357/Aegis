"""Tests for Google single sign-on login."""

import json
from unittest.mock import patch

from django.test import TestCase

from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Membership, WorkspaceSSOSettings
from apps.workspaces.services import create_workspace


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class GoogleSSOTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.sso = WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="google",
            domain="example.com",
            client_id="client-123",
        )
        self.client = APIClient()

    def claims(self, email="new@example.com", aud="client-123"):
        return {
            "email": email,
            "email_verified": "true",
            "name": "New User",
            "aud": aud,
        }

    def test_success_creates_user_and_links_workspace(self):
        with patch("apps.accounts.services.urllib.request.urlopen", return_value=FakeResponse(self.claims())):
            response = self.client.post(
                "/api/v1/auth/sso/google/",
                {"id_token": "token", "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.email_verified)
        self.assertTrue(Membership.objects.filter(workspace=self.workspace, user=user).exists())

    def test_bad_token_returns_400(self):
        with patch("apps.accounts.services.urllib.request.urlopen", side_effect=Exception("bad")):
            response = self.client.post(
                "/api/v1/auth/sso/google/",
                {"id_token": "token", "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 400)

    def test_unconfigured_workspace_returns_400(self):
        other = create_workspace(name="Other", owner=self.owner)
        with patch("apps.accounts.services.urllib.request.urlopen", return_value=FakeResponse(self.claims())):
            response = self.client.post(
                "/api/v1/auth/sso/google/",
                {"id_token": "token", "workspace_slug": other.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 400)

    def test_wrong_audience_returns_400(self):
        with patch("apps.accounts.services.urllib.request.urlopen", return_value=FakeResponse(self.claims(aud="wrong"))):
            response = self.client.post(
                "/api/v1/auth/sso/google/",
                {"id_token": "token", "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 400)

    def test_account_linking_existing_user(self):
        existing = User.objects.create_user(email="new@example.com", password="x")
        with patch("apps.accounts.services.urllib.request.urlopen", return_value=FakeResponse(self.claims())):
            response = self.client.post(
                "/api/v1/auth/sso/google/",
                {"id_token": "token", "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Membership.objects.filter(workspace=self.workspace, user=existing).exists())

    def test_sso_settings_update(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {"provider": "google", "domain": "example.com", "client_id": "new-client"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.sso.refresh_from_db()
        self.assertEqual(self.sso.client_id, "new-client")