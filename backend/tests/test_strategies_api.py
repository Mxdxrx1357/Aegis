"""API tests for workspace-scoped strategies and immutable versions."""

from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyInputError,
    StrategySandboxError,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


def make_user(email: str) -> User:
    return User.objects.create_user(email=email)


class StrategyApiTestCase(TestCase):
    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.admin = make_user("admin@example.com")
        self.member = make_user("member@example.com")
        self.viewer = make_user("viewer@example.com")
        self.outsider = make_user("outsider@example.com")
        self.workspace = create_workspace(name="Trading Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.admin, role=Membership.Role.ADMIN)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.strategy = create_strategy(
            workspace=self.workspace,
            name="Momentum",
            description="Trend following.",
            created_by=self.owner,
        )
        self.client = APIClient()

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def list_url(self, workspace=None):
        return reverse(
            "strategies:list-create",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def detail_url(self, strategy=None, workspace=None):
        return reverse(
            "strategies:detail",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "strategy_id": (strategy or self.strategy).id,
            },
        )

    def versions_url(self, strategy=None, workspace=None):
        return reverse(
            "strategies:version-list-create",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "strategy_id": (strategy or self.strategy).id,
            },
        )

    def version_detail_url(self, version, strategy=None, workspace=None):
        return reverse(
            "strategies:version-detail",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "strategy_id": (strategy or self.strategy).id,
                "version_id": version.id,
            },
        )


class StrategyListApiTests(StrategyApiTestCase):
    def test_list_requires_authentication(self):
        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_any_member_can_list_strategies(self):
        for user in (self.owner, self.admin, self.member, self.viewer):
            self.authenticate(user)
            response = self.client.get(self.list_url())
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(len(response.data), 1)
            self.assertEqual(response.data[0]["name"], "Momentum")
            self.assertEqual(response.data[0]["id"], str(self.strategy.id))
            self.assertEqual(response.data[0]["workspace_id"], str(self.workspace.id))
            self.assertEqual(response.data[0]["description"], "Trend following.")

    def test_list_is_scoped_to_workspace(self):
        other = create_workspace(name="Other Desk", owner=self.outsider)
        create_strategy(workspace=other, name="Carry", created_by=self.outsider)
        self.authenticate(self.member)

        response = self.client.get(self.list_url())

        self.assertEqual([item["name"] for item in response.data], ["Momentum"])

    def test_non_member_gets_404(self):
        self.authenticate(self.outsider)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class StrategyCreateApiTests(StrategyApiTestCase):
    def test_owner_admin_and_member_can_create(self):
        for user in (self.owner, self.admin, self.member):
            self.authenticate(user)
            response = self.client.post(
                self.list_url(),
                {"name": f"Strategy {user.email}", "description": "New idea."},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["workspace_id"], str(self.workspace.id))
            self.assertEqual(response.data["created_by_id"], str(user.id))
            self.assertEqual(response.data["description"], "New idea.")

    def test_viewer_cannot_create(self):
        self.authenticate(self.viewer)

        response = self.client.post(self.list_url(), {"name": "New Idea"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("detail", response.data)
        self.assertFalse(self.workspace.strategies.filter(name="New Idea").exists())

    def test_non_member_cannot_create(self):
        self.authenticate(self.outsider)

        response = self.client.post(self.list_url(), {"name": "New Idea"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_requires_authentication(self):
        response = self.client.post(self.list_url(), {"name": "New Idea"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_rejects_blank_name(self):
        self.authenticate(self.member)

        response = self.client.post(self.list_url(), {"name": "   "}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_create_rejects_duplicate_name_in_workspace(self):
        self.authenticate(self.member)

        response = self.client.post(self.list_url(), {"name": "Momentum"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_create_ignores_client_creator_and_workspace(self):
        other = create_workspace(name="Other Desk", owner=self.outsider)
        self.authenticate(self.member)

        response = self.client.post(
            self.list_url(),
            {
                "name": "New Idea",
                "created_by_id": str(self.owner.id),
                "workspace_id": str(other.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["created_by_id"], str(self.member.id))
        self.assertEqual(response.data["workspace_id"], str(self.workspace.id))


class StrategyDetailApiTests(StrategyApiTestCase):
    def test_member_can_get_detail(self):
        self.authenticate(self.viewer)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Momentum")

    def test_detail_requires_authentication(self):
        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_member_gets_404(self):
        self.authenticate(self.outsider)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_strategy_from_other_workspace_returns_404(self):
        other = create_workspace(name="Other Desk", owner=self.outsider)
        foreign = create_strategy(workspace=other, name="Carry", created_by=self.outsider)
        self.authenticate(self.owner)

        response = self.client.get(self.detail_url(strategy=foreign))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unknown_strategy_returns_404(self):
        self.authenticate(self.member)

        response = self.client.get(
            reverse(
                "strategies:detail",
                kwargs={
                    "workspace_id": self.workspace.id,
                    "strategy_id": "00000000-0000-0000-0000-000000000000",
                },
            )
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_strategies_cannot_be_updated_or_deleted(self):
        self.authenticate(self.owner)
        for method in (self.client.put, self.client.patch, self.client.delete):
            response = method(self.detail_url(), {"name": "Changed"}, format="json")
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class StrategyVersionListCreateApiTests(StrategyApiTestCase):
    def test_list_returns_versions_newest_first(self):
        first = add_strategy_version(strategy=self.strategy, code="return []")
        second = add_strategy_version(
            strategy=self.strategy, code="return [1]", parameters={"window": 5}
        )
        self.authenticate(self.viewer)

        response = self.client.get(self.versions_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["version"] for item in response.data], [2, 1])
        self.assertEqual(response.data[0]["id"], str(second.id))
        self.assertEqual(response.data[0]["code"], "return [1]")
        self.assertEqual(response.data[0]["parameters"], {"window": 5})
        self.assertEqual(response.data[0]["strategy_id"], str(self.strategy.id))
        self.assertEqual(response.data[1]["id"], str(first.id))

    def test_list_requires_authentication(self):
        response = self.client.get(self.versions_url())

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_for_non_member_returns_404(self):
        self.authenticate(self.outsider)

        response = self.client.get(self.versions_url())

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_only_shows_versions_of_that_strategy(self):
        add_strategy_version(strategy=self.strategy, code="return []")
        other = create_strategy(workspace=self.workspace, name="Carry")
        add_strategy_version(strategy=other, code="return [9]")
        self.authenticate(self.member)

        response = self.client.get(self.versions_url())

        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["code"], "return []")

    def test_owner_admin_and_member_can_create_versions(self):
        for index, user in enumerate((self.owner, self.admin, self.member), start=1):
            self.authenticate(user)
            response = self.client.post(
                self.versions_url(),
                {"code": f"return {index}", "parameters": {"window": index}},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["version"], index)
            self.assertEqual(response.data["created_by_id"], str(user.id))
            self.assertEqual(response.data["parameters"], {"window": index})
            self.assertIsInstance(response.data["id"], str)

    def test_viewer_cannot_create_version(self):
        self.authenticate(self.viewer)

        response = self.client.post(
            self.versions_url(), {"code": "return []"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_non_member_cannot_create_version(self):
        self.authenticate(self.outsider)

        response = self.client.post(
            self.versions_url(), {"code": "return []"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_create_version_requires_authentication(self):
        response = self.client.post(
            self.versions_url(), {"code": "return []"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_version_rejects_empty_or_blank_code(self):
        self.authenticate(self.member)

        for code in ("", "   "):
            response = self.client.post(
                self.versions_url(), {"code": code}, format="json"
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("code", response.data)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_create_version_defaults_parameters_to_empty_object(self):
        self.authenticate(self.member)

        response = self.client.post(
            self.versions_url(), {"code": "return []"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["parameters"], {})

    def test_create_version_rejects_non_object_parameters(self):
        self.authenticate(self.member)

        response = self.client.post(
            self.versions_url(),
            {"code": "return []", "parameters": [1, 2]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("parameters", response.data)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_versions_of_other_workspace_return_404(self):
        other = create_workspace(name="Other Desk", owner=self.outsider)
        foreign = create_strategy(workspace=other, name="Carry", created_by=self.outsider)
        self.authenticate(self.owner)

        response = self.client.post(
            self.versions_url(strategy=foreign), {"code": "return []"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(StrategyVersion.objects.count(), 0)


class StrategyVersionDetailApiTests(StrategyApiTestCase):
    def setUp(self):
        super().setUp()
        self.version = add_strategy_version(
            strategy=self.strategy, code="return [1]", parameters={"window": 5}
        )

    def test_member_can_get_version(self):
        self.authenticate(self.viewer)

        response = self.client.get(self.version_detail_url(self.version))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["version"], 1)
        self.assertEqual(response.data["code"], "return [1]")
        self.assertEqual(response.data["parameters"], {"window": 5})

    def test_non_member_gets_404(self):
        self.authenticate(self.outsider)

        response = self.client.get(self.version_detail_url(self.version))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_version_under_wrong_strategy_returns_404(self):
        other = create_strategy(workspace=self.workspace, name="Carry")
        self.authenticate(self.member)

        response = self.client.get(
            self.version_detail_url(self.version, strategy=other)
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_versions_cannot_be_updated_or_deleted(self):
        self.authenticate(self.owner)
        url = self.version_detail_url(self.version)

        for method in (self.client.put, self.client.patch, self.client.delete):
            response = method(url, {"code": "changed"}, format="json")
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        self.version.refresh_from_db()
        self.assertEqual(self.version.code, "return [1]")
        self.assertEqual(self.version.version, 1)


class StrategyVersionRunApiTests(StrategyApiTestCase):
    def setUp(self):
        super().setUp()
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={"window": 5},
            created_by=self.owner,
        )

    def run_url(self, version=None, strategy=None, workspace=None):
        return reverse(
            "strategies:version-run",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "strategy_id": (strategy or self.strategy).id,
                "version_id": (version or self.version).id,
            },
        )

    def run_with(self, fake, payload=None, user=None):
        self.authenticate(user or self.member)
        with patch("apps.strategies.views.get_runner", return_value=fake):
            return self.client.post(
                self.run_url(),
                payload if payload is not None else {"prices": [100, 101]},
                format="json",
            )

    def test_run_requires_authentication(self):
        fake = FakeStrategyRunner()
        with patch("apps.strategies.views.get_runner", return_value=fake):
            response = self.client.post(self.run_url(), {"prices": [100]}, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(fake.calls, [])

    def test_viewer_cannot_run(self):
        fake = FakeStrategyRunner()

        response = self.run_with(fake, user=self.viewer)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(fake.calls, [])

    def test_non_member_gets_404(self):
        fake = FakeStrategyRunner()

        response = self.run_with(fake, user=self.outsider)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(fake.calls, [])

    def test_owner_admin_and_member_can_run(self):
        for user in (self.owner, self.admin, self.member):
            fake = FakeStrategyRunner(signals=[1, 0])
            response = self.run_with(fake, user=user)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data, {"signals": [1, 0]})
            self.assertEqual(len(fake.calls), 1)
            request = fake.calls[0]
            self.assertEqual(request.code, self.version.code)
            self.assertEqual(request.prices, [100.0, 101.0])
            self.assertEqual(request.parameters, {"window": 5})
            self.assertEqual(request.strategy_version_id, str(self.version.pk))
            self.assertEqual(request.trigger, "api")

    def test_run_parameters_override_version_defaults(self):
        fake = FakeStrategyRunner()

        response = self.run_with(
            fake, {"prices": [100, 101, 102], "parameters": {"window": 10}}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(fake.calls[0].parameters, {"window": 10})
        self.assertEqual(response.data, {"signals": [0, 0, 0]})

    def test_run_rejects_bad_prices_in_serializer(self):
        fake = FakeStrategyRunner()

        for payload in ({}, {"prices": []}, {"prices": ["abc"]}):
            response = self.run_with(fake, payload)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("prices", response.data)
        self.assertEqual(fake.calls, [])

    def test_run_maps_input_error_to_400(self):
        fake = FakeStrategyRunner()

        response = self.run_with(fake, {"prices": [100, -5]})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("greater than zero", response.data["detail"])
        self.assertEqual(fake.calls, [])

    def test_run_rejects_non_object_parameters(self):
        fake = FakeStrategyRunner()

        response = self.run_with(fake, {"prices": [100], "parameters": [1, 2]})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("parameters", response.data)
        self.assertEqual(fake.calls, [])

    def test_run_maps_sandbox_error_to_generic_502(self):
        fake = FakeStrategyRunner(error=StrategySandboxError("internal trap details"))

        response = self.run_with(fake)

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data, {"detail": "The strategy sandbox failed."})
        self.assertEqual(len(fake.calls), 1)

    def test_run_maps_output_error_to_502(self):
        fake = FakeStrategyRunner(signals=[1])

        response = self.run_with(fake, {"prices": [100, 101]})

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertIn("detail", response.data)

    def test_runner_input_error_from_runner_is_mapped_to_400(self):
        fake = FakeStrategyRunner(error=StrategyInputError("bad data"))

        response = self.run_with(fake)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {"detail": "bad data"})

    def test_run_version_from_other_strategy_or_workspace_returns_404(self):
        other_strategy = create_strategy(workspace=self.workspace, name="Carry")
        fake = FakeStrategyRunner()
        self.authenticate(self.member)
        with patch("apps.strategies.views.get_runner", return_value=fake):
            response = self.client.post(
                self.run_url(strategy=other_strategy), {"prices": [100]}, format="json"
            )
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

            other_workspace = create_workspace(name="Other Desk", owner=self.outsider)
            response = self.client.post(
                self.run_url(workspace=other_workspace), {"prices": [100]}, format="json"
            )
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(fake.calls, [])
