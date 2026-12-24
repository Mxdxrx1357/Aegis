"""Tests for Microsoft Entra ID and generic OpenID Connect SSO."""

import base64
import json
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.core import signing
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Membership, WorkspaceSSOSettings
from apps.workspaces.services import create_workspace


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def int_b64url(value: int) -> str:
    return b64url(value.to_bytes((value.bit_length() + 7) // 8, "big"))


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OIDCSSOTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        numbers = cls.private_key.public_key().public_numbers()
        cls.jwks = {
            "keys": [
                {
                    "kty": "RSA",
                    "kid": "key-1",
                    "alg": "RS256",
                    "use": "sig",
                    "n": int_b64url(numbers.n),
                    "e": int_b64url(numbers.e),
                }
            ]
        }

    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.client = APIClient()

    def discovery(self, issuer, *, tenant=False):
        base = issuer.rstrip("/")
        return {
            "issuer": issuer + "/{tenantid}" if tenant else issuer,
            "authorization_endpoint": base + "/authorize",
            "token_endpoint": base + "/token",
            "jwks_uri": base + "/keys",
        }

    def make_token(self, claims, *, kid="key-1"):
        header = {"alg": "RS256", "typ": "JWT", "kid": kid}
        encoded_header = b64url(json.dumps(header, separators=(",", ":")).encode())
        encoded_claims = b64url(json.dumps(claims, separators=(",", ":")).encode())
        signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
        signature = self.private_key.sign(
            signing_input, padding.PKCS1v15(), hashes.SHA256()
        )
        return f"{encoded_header}.{encoded_claims}.{b64url(signature)}"

    def provider_patch(self, discovery, *, token_response=None, recorded=None):
        def fake_urlopen(request, timeout=10):
            url = getattr(request, "full_url", request)
            if recorded is not None:
                recorded.append((url, getattr(request, "data", None)))
            if url.endswith("/.well-known/openid-configuration"):
                return FakeResponse(discovery)
            if url == discovery["jwks_uri"]:
                return FakeResponse(self.jwks)
            if url == discovery["token_endpoint"] and token_response is not None:
                return FakeResponse(token_response)
            raise Exception(f"unexpected URL {url}")

        return patch("apps.accounts.services.urllib.request.urlopen", side_effect=fake_urlopen)

    def microsoft_setup(self, tenant="tenant-123"):
        issuer = f"https://login.microsoftonline.com/{tenant}/v2.0"
        WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="microsoft",
            domain="example.com",
            client_id="client-123",
            tenant_id=tenant,
        )
        return issuer, self.discovery(issuer)

    def microsoft_claims(self, **overrides):
        claims = {
            "iss": "https://login.microsoftonline.com/tenant-123/v2.0",
            "aud": "client-123",
            "tid": "tenant-123",
            "email": "new@example.com",
            "name": "New User",
            "exp": int(timezone.now().timestamp()) + 600,
            "iat": int(timezone.now().timestamp()),
        }
        claims.update(overrides)
        return claims

    def test_microsoft_id_token_creates_user_and_membership(self):
        issuer, discovery = self.microsoft_setup()
        token = self.make_token(self.microsoft_claims())
        with self.provider_patch(discovery):
            response = self.client.post(
                "/api/v1/auth/sso/microsoft/",
                {"id_token": token, "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 200, response.data)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.email_verified)
        self.assertTrue(
            Membership.objects.filter(workspace=self.workspace, user=user).exists()
        )

    def test_generic_oidc_code_exchange_and_callback(self):
        issuer = "https://idp.example.com"
        discovery = self.discovery(issuer)
        WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="oidc",
            domain="example.com",
            client_id="oidc-client",
            client_secret="top-secret",
            issuer=issuer,
        )
        token = self.make_token(
            {
                "iss": issuer,
                "aud": "oidc-client",
                "email": "code@example.com",
                "exp": int(timezone.now().timestamp()) + 600,
            }
        )
        recorded = []
        with self.provider_patch(
            discovery, token_response={"id_token": token}, recorded=recorded
        ):
            direct = self.client.post(
                "/api/v1/auth/sso/oidc/",
                {
                    "code": "auth-code",
                    "redirect_uri": "http://localhost:3000/sso/callback",
                    "workspace_slug": self.workspace.slug,
                },
                format="json",
            )
        self.assertEqual(direct.status_code, 200, direct.data)
        self.assertTrue(User.objects.filter(email="code@example.com").exists())
        token_posts = [data for url, data in recorded if url.endswith("/token")]
        self.assertEqual(len(token_posts), 1)
        form = parse_qs(token_posts[0].decode())
        self.assertEqual(form["client_secret"], ["top-secret"])
        self.assertEqual(form["code"], ["auth-code"])

        state = signing.dumps(
            {
                "workspace_id": str(self.workspace.id),
                "provider": "oidc",
                "redirect_uri": "http://localhost:3000/sso/callback",
            },
            salt="aegis-sso",
            compress=True,
        )
        callback_token = self.make_token(
            {
                "iss": issuer,
                "aud": "oidc-client",
                "preferred_username": "callback@example.com",
                "exp": int(timezone.now().timestamp()) + 600,
            }
        )
        with self.provider_patch(
            discovery, token_response={"id_token": callback_token}
        ):
            callback = self.client.post(
                "/api/v1/auth/sso/callback/",
                {"code": "auth-code-2", "state": state},
                format="json",
            )
        self.assertEqual(callback.status_code, 200, callback.data)
        self.assertTrue(User.objects.filter(email="callback@example.com").exists())

    def test_authorize_url_and_settings_hide_secret(self):
        issuer = "https://idp.example.com"
        discovery = self.discovery(issuer)
        WorkspaceSSOSettings.objects.create(
            workspace=self.workspace,
            provider="oidc",
            domain="example.com",
            client_id="oidc-client",
            issuer=issuer,
        )
        self.client.force_authenticate(user=self.owner)
        updated = self.client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {
                "provider": "oidc",
                "domain": "Example.com",
                "client_id": "new-client",
                "issuer": issuer + "/",
                "client_secret": "hidden-secret",
            },
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["domain"], "example.com")
        self.assertEqual(updated.data["issuer"], issuer)
        self.assertTrue(updated.data["has_client_secret"])
        self.assertNotIn("client_secret", updated.data)
        self.assertNotIn("hidden-secret", json.dumps(updated.data))
        bad = self.client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {"provider": "unknown"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)
        self.client.force_authenticate(user=None)
        recorded = []
        with self.provider_patch(discovery, recorded=recorded):
            authorize = self.client.get(
                "/api/v1/auth/sso/authorize/",
                {
                    "workspace_slug": self.workspace.slug,
                    "redirect_uri": "http://localhost:3000/sso/callback",
                },
            )
        self.assertEqual(authorize.status_code, 200, authorize.data)
        self.assertTrue(authorize.data["authorize_url"].startswith(issuer + "/authorize?"))
        self.assertIn("client_id=new-client", authorize.data["authorize_url"])

    def test_provider_rejections(self):
        issuer, discovery = self.microsoft_setup()
        cases = [
            (self.microsoft_claims(email="user@other.com"), 400),
            (self.microsoft_claims(aud="wrong"), 400),
            (self.microsoft_claims(exp=int(timezone.now().timestamp()) - 3600), 400),
            (self.microsoft_claims(iss="https://evil.example.com/v2.0"), 400),
            (self.microsoft_claims(email_verified=False), 400),
        ]
        for claims, expected in cases:
            token = self.make_token(claims)
            with self.provider_patch(discovery):
                response = self.client.post(
                    "/api/v1/auth/sso/microsoft/",
                    {"id_token": token, "workspace_slug": self.workspace.slug},
                    format="json",
                )
            self.assertEqual(response.status_code, expected, claims)
        WorkspaceSSOSettings.objects.filter(workspace=self.workspace).update(
            provider="google"
        )
        with self.provider_patch(discovery):
            response = self.client.post(
                "/api/v1/auth/sso/microsoft/",
                {
                    "id_token": self.make_token(self.microsoft_claims()),
                    "workspace_slug": self.workspace.slug,
                },
                format="json",
            )
        self.assertEqual(response.status_code, 400)

    def test_tampered_token_signature_is_rejected(self):
        _issuer, discovery = self.microsoft_setup()
        token = self.make_token(self.microsoft_claims())
        header, payload, signature = token.split(".")
        tampered = f"{header}.{payload}.{signature[:-4]}AAAA"
        with self.provider_patch(discovery):
            response = self.client.post(
                "/api/v1/auth/sso/microsoft/",
                {"id_token": tampered, "workspace_slug": self.workspace.slug},
                format="json",
            )
        self.assertEqual(response.status_code, 400)


class OIDCSecretStorageTests(OIDCSSOTests):
    def test_settings_patch_encrypts_secret_and_exchange_decrypts_it(self):
        from apps.workspaces.secrets import decrypt_secret, secret_is_encrypted

        issuer = "https://idp.example.com"
        discovery = self.discovery(issuer)
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {
                "provider": "oidc",
                "domain": "example.com",
                "client_id": "oidc-client",
                "issuer": issuer,
                "client_secret": "hidden-secret",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        sso = WorkspaceSSOSettings.objects.get(workspace=self.workspace)
        self.assertNotEqual(sso.client_secret, "hidden-secret")
        self.assertNotIn("hidden-secret", sso.client_secret)
        self.assertTrue(secret_is_encrypted(sso.client_secret))
        self.assertEqual(decrypt_secret(sso.client_secret), "hidden-secret")
        from apps.workspaces.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.sso_updated"
            ).exists()
        )
        token = self.make_token(
            {
                "iss": issuer,
                "aud": "oidc-client",
                "email": "encrypted@example.com",
                "exp": int(timezone.now().timestamp()) + 600,
            }
        )
        recorded = []
        self.client.force_authenticate(user=None)
        with self.provider_patch(
            discovery, token_response={"id_token": token}, recorded=recorded
        ):
            login = self.client.post(
                "/api/v1/auth/sso/oidc/",
                {
                    "code": "auth-code",
                    "redirect_uri": "http://localhost:3000/sso/callback",
                    "workspace_slug": self.workspace.slug,
                },
                format="json",
            )
        self.assertEqual(login.status_code, 200, login.data)
        form = parse_qs(
            next(data for url, data in recorded if url.endswith("/token")).decode()
        )
        self.assertEqual(form["client_secret"], ["hidden-secret"])
