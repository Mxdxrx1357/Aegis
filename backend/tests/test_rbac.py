from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.access import (
    MANAGE_BILLING,
    MANAGE_SSO,
    MANAGE_TOKENS,
    has_capability,
    role_capabilities,
)
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


class RoleCapabilityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="o@example.com", password="pass12345")
        self.admin = User.objects.create_user(email="a@example.com", password="pass12345")
        self.member = User.objects.create_user(email="m@example.com", password="pass12345")
        self.viewer = User.objects.create_user(email="v@example.com", password="pass12345")
        self.workspace = create_workspace(name="RBAC", owner=self.owner)
        self.admin_membership = add_member(
            workspace=self.workspace, user=self.admin, role=Membership.Role.ADMIN
        )
        self.member_membership = add_member(
            workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER
        )
        self.viewer_membership = add_member(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )

    def test_capability_sets(self):
        self.assertTrue(has_capability(self.admin_membership, MANAGE_SSO))
        self.assertFalse(has_capability(self.member_membership, MANAGE_SSO))
        self.assertIn(MANAGE_TOKENS, role_capabilities(Membership.Role.ADMIN))
        self.assertNotIn(MANAGE_BILLING, role_capabilities(Membership.Role.ADMIN))
        self.assertEqual(role_capabilities(Membership.Role.VIEWER), ["workspace.read"])

    def test_member_cannot_manage_sso(self):
        client = APIClient()
        client.force_login(self.member)
        response = client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {"provider": "google"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_manage_sso(self):
        client = APIClient()
        client.force_login(self.admin)
        response = client.patch(
            f"/api/v1/workspaces/{self.workspace.id}/sso/",
            {"provider": "google"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def test_roles_endpoint(self):
        client = APIClient()
        client.force_login(self.viewer)
        response = client.get(f"/api/v1/workspaces/{self.workspace.id}/roles/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], Membership.Role.VIEWER)
        self.assertEqual(response.json()["capabilities"], ["workspace.read"])
