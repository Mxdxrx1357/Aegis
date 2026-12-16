"""API tests for listing and creating workspaces."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import Membership, Workspace
from apps.workspaces.services import add_member, create_workspace

PASSWORD = "Vault-9-River-2026!"


class WorkspaceApiTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com", password=PASSWORD)
        self.other = User.objects.create_user(email="other@example.com", password=PASSWORD)
        self.client = APIClient()

    def tearDown(self):
        cache.clear()

    def list_url(self):
        return reverse("workspaces:list-create")


class WorkspaceAuthTests(WorkspaceApiTestCase):
    def test_list_requires_authentication(self):
        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_requires_authentication(self):
        response = self.client.post(self.list_url(), {"name": "Desk"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Workspace.objects.count(), 0)


class WorkspaceCreateApiTests(WorkspaceApiTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.owner)

    def test_create_workspace_returns_201_and_owner_membership(self):
        response = self.client.post(self.list_url(), {"name": "Trading Desk"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Trading Desk")
        self.assertEqual(response.data["slug"], "trading-desk")
        self.assertEqual(response.data["role"], Membership.Role.OWNER)
        self.assertTrue(response.data["is_active"])
        self.assertIsInstance(response.data["id"], str)

        workspace = Workspace.objects.get(pk=response.data["id"])
        self.assertEqual(workspace.created_by, self.owner)
        membership = Membership.objects.get(workspace=workspace, user=self.owner)
        self.assertEqual(membership.role, Membership.Role.OWNER)

    def test_create_workspace_accepts_explicit_slug(self):
        response = self.client.post(
            self.list_url(), {"name": "Trading Desk", "slug": "my-desk"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["slug"], "my-desk")

    def test_create_workspace_rejects_duplicate_slug(self):
        create_workspace(name="First Desk", owner=self.owner, slug="my-desk")

        response = self.client.post(
            self.list_url(), {"name": "Second Desk", "slug": "my-desk"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("slug", response.data)
        self.assertEqual(Workspace.objects.count(), 1)

    def test_create_workspace_rejects_blank_name(self):
        response = self.client.post(self.list_url(), {"name": "   "}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)
        self.assertEqual(Workspace.objects.count(), 0)
        self.assertEqual(Membership.objects.count(), 0)

    def test_create_workspace_ignores_client_owner_and_role(self):
        create_workspace(name="Other Desk", owner=self.other, slug="other-desk")

        response = self.client.post(
            self.list_url(),
            {
                "name": "Trading Desk",
                "created_by": str(self.other.id),
                "owner": str(self.other.id),
                "role": "viewer",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], Membership.Role.OWNER)
        workspace = Workspace.objects.get(pk=response.data["id"])
        self.assertEqual(workspace.created_by, self.owner)
        self.assertFalse(Membership.objects.filter(workspace=workspace, user=self.other).exists())

    def test_created_workspace_appears_in_list(self):
        self.client.post(self.list_url(), {"name": "Trading Desk"}, format="json")

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["slug"], "trading-desk")
        self.assertEqual(response.data[0]["role"], Membership.Role.OWNER)


class WorkspaceListApiTests(WorkspaceApiTestCase):
    def setUp(self):
        super().setUp()
        self.owned = create_workspace(name="Owned Desk", owner=self.owner)
        self.shared = create_workspace(name="Shared Desk", owner=self.other)
        add_member(workspace=self.shared, user=self.owner, role=Membership.Role.MEMBER)
        self.foreign = create_workspace(name="Foreign Desk", owner=self.other)
        self.client.force_authenticate(user=self.owner)

    def test_list_returns_only_workspaces_with_membership(self):
        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned = {item["id"]: item for item in response.data}
        self.assertEqual(set(returned), {str(self.owned.id), str(self.shared.id)})
        self.assertNotIn(str(self.foreign.id), returned)

    def test_list_includes_callers_role(self):
        response = self.client.get(self.list_url())

        returned = {item["slug"]: item for item in response.data}
        self.assertEqual(returned["owned-desk"]["role"], Membership.Role.OWNER)
        self.assertEqual(returned["shared-desk"]["role"], Membership.Role.MEMBER)

    def test_list_is_ordered_by_name(self):
        create_workspace(name="Alpha Desk", owner=self.owner)

        response = self.client.get(self.list_url())

        names = [item["name"] for item in response.data]
        self.assertEqual(names, sorted(names))
        self.assertEqual(names, ["Alpha Desk", "Owned Desk", "Shared Desk"])

    def test_list_returns_one_row_per_workspace(self):
        response = self.client.get(self.list_url())

        slugs = [item["slug"] for item in response.data]
        self.assertEqual(len(slugs), len(set(slugs)))

    def test_user_without_workspaces_gets_empty_list(self):
        self.client.force_authenticate(user=User.objects.create_user(
            email="new@example.com", password=PASSWORD
        ))

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])
