"""Model and service tests for strategies and immutable versions."""

import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import User
from apps.strategies.models import Strategy, StrategyVersion
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Workspace
from apps.workspaces.services import create_workspace


def make_user(email: str = "owner@example.com") -> User:
    return User.objects.create_user(email=email)


def make_workspace(
    owner: User, name: str = "Trading Desk", slug: str = "trading-desk"
) -> Workspace:
    return create_workspace(name=name, slug=slug, owner=owner)


def make_strategy(workspace: Workspace, **overrides) -> Strategy:
    data = {
        "workspace": workspace,
        "name": "Momentum",
        "description": "Buy when the trend is up.",
    }
    data.update(overrides)
    return Strategy.objects.create(**data)


def make_version(strategy: Strategy, **overrides) -> StrategyVersion:
    data = {
        "strategy": strategy,
        "version": 1,
        "code": "def generate_signals(prices, parameters):\n    return []\n",
        "parameters": {"window": 20},
    }
    data.update(overrides)
    return StrategyVersion.objects.create(**data)


class StrategyModelTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.workspace = make_workspace(self.owner)

    def test_defaults_and_uuid_primary_key(self):
        strategy = make_strategy(self.workspace, created_by=self.owner)

        self.assertIsInstance(strategy.id, uuid.UUID)
        self.assertEqual(str(strategy), "Momentum")
        self.assertEqual(strategy.workspace, self.workspace)
        self.assertIsNotNone(strategy.created_at)
        self.assertIsNotNone(strategy.updated_at)

    def test_name_is_unique_per_workspace(self):
        make_strategy(self.workspace, name="Momentum")

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_strategy(self.workspace, name="Momentum")

        # The same name is allowed in another workspace.
        other = make_workspace(self.owner, name="Second Desk", slug="second-desk")
        strategy = make_strategy(other, name="Momentum")
        self.assertEqual(strategy.workspace, other)

    def test_database_rejects_empty_name(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_strategy(self.workspace, name="")

    def test_clean_strips_name_and_rejects_empty(self):
        strategy = Strategy(workspace=self.workspace, name="  Momentum  ")
        strategy.clean()
        self.assertEqual(strategy.name, "Momentum")

        empty = Strategy(workspace=self.workspace, name="   ")
        with self.assertRaises(ValidationError) as ctx:
            empty.clean()
        self.assertIn("name", ctx.exception.message_dict)

    def test_deleting_workspace_cascades_strategies_and_versions(self):
        strategy = make_strategy(self.workspace)
        make_version(strategy)

        self.workspace.delete()

        self.assertEqual(Strategy.objects.count(), 0)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_deleting_creator_keeps_strategy_with_null_creator(self):
        creator = make_user("creator@example.com")
        strategy = make_strategy(self.workspace, created_by=creator)

        creator.delete()
        strategy.refresh_from_db()

        self.assertIsNone(strategy.created_by)
        self.assertTrue(Strategy.objects.filter(pk=strategy.pk).exists())


class StrategyVersionModelTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.workspace = make_workspace(self.owner)
        self.strategy = make_strategy(self.workspace)

    def test_create_version(self):
        version = make_version(self.strategy, created_by=self.owner)

        self.assertIsInstance(version.id, uuid.UUID)
        self.assertEqual(version.parameters, {"window": 20})
        self.assertEqual(str(version), "Momentum v1")
        self.assertIsNotNone(version.created_at)

    def test_version_number_is_unique_per_strategy(self):
        make_version(self.strategy, version=1)

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_version(self.strategy, version=1)

        # Another strategy can start at version 1.
        other = make_strategy(self.workspace, name="Mean Reversion")
        version = make_version(other, version=1)
        self.assertEqual(version.strategy, other)

    def test_database_rejects_version_below_one(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_version(self.strategy, version=0)

    def test_database_rejects_empty_code(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_version(self.strategy, code="")

    def test_saving_an_existing_version_raises_and_keeps_data(self):
        version = make_version(self.strategy)
        version.code = "changed"

        with self.assertRaises(ValidationError):
            version.save()

        stored = StrategyVersion.objects.get(pk=version.pk)
        self.assertNotEqual(stored.code, "changed")

    def test_queryset_update_raises(self):
        make_version(self.strategy)

        with self.assertRaises(ValidationError):
            StrategyVersion.objects.filter(strategy=self.strategy).update(code="changed")

        self.assertNotEqual(StrategyVersion.objects.get().code, "changed")

    def test_clean_rejects_bad_fields(self):
        with self.assertRaises(ValidationError) as ctx:
            StrategyVersion(
                strategy=self.strategy, version=1, code="   "
            ).clean()
        self.assertIn("code", ctx.exception.message_dict)

        with self.assertRaises(ValidationError) as ctx:
            StrategyVersion(
                strategy=self.strategy, version=0, code="return []"
            ).clean()
        self.assertIn("version", ctx.exception.message_dict)

        with self.assertRaises(ValidationError) as ctx:
            StrategyVersion(
                strategy=self.strategy, version=1, code="return []", parameters=[1, 2]
            ).clean()
        self.assertIn("parameters", ctx.exception.message_dict)

    def test_clean_accepts_valid_version(self):
        version = StrategyVersion(
            strategy=self.strategy, version=1, code="return []", parameters={"window": 20}
        )
        version.clean()  # Must not raise.

    def test_deleting_strategy_cascades_versions(self):
        make_version(self.strategy, version=1)
        make_version(self.strategy, version=2)

        self.strategy.delete()

        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_versions_ordered_newest_first(self):
        first = make_version(self.strategy, version=1)
        second = make_version(self.strategy, version=2)

        self.assertEqual(list(self.strategy.versions.all()), [second, first])


class StrategyServiceTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.workspace = make_workspace(self.owner)

    def test_create_strategy_strips_name(self):
        strategy = create_strategy(
            workspace=self.workspace,
            name="  Momentum  ",
            description="  Trend following  ",
            created_by=self.owner,
        )

        self.assertEqual(strategy.name, "Momentum")
        self.assertEqual(strategy.description, "Trend following")
        self.assertEqual(strategy.workspace, self.workspace)
        self.assertEqual(strategy.created_by, self.owner)

    def test_create_strategy_rejects_empty_name(self):
        with self.assertRaises(ValidationError) as ctx:
            create_strategy(workspace=self.workspace, name="   ")
        self.assertIn("name", ctx.exception.message_dict)
        self.assertEqual(Strategy.objects.count(), 0)

    def test_create_strategy_rejects_duplicate_name_in_workspace(self):
        create_strategy(workspace=self.workspace, name="Momentum")

        with self.assertRaises(ValidationError) as ctx:
            create_strategy(workspace=self.workspace, name="Momentum")
        self.assertIn("name", ctx.exception.message_dict)
        self.assertEqual(Strategy.objects.count(), 1)

    def test_create_strategy_allows_same_name_in_another_workspace(self):
        other = make_workspace(self.owner, name="Second Desk", slug="second-desk")

        first = create_strategy(workspace=self.workspace, name="Momentum")
        second = create_strategy(workspace=other, name="Momentum")

        self.assertNotEqual(first.pk, second.pk)

    def test_services_record_audit_events(self):
        strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        add_strategy_version(strategy=strategy, code="return []", created_by=self.owner)

        actions = list(
            AuditLog.objects.filter(workspace=self.workspace)
            .order_by("id")
            .values_list("action", flat=True)
        )
        self.assertEqual(
            actions,
            ["workspace.created", "strategy.created", "strategy.version_added"],
        )

    def test_add_strategy_version_numbers_sequentially(self):
        strategy = create_strategy(workspace=self.workspace, name="Momentum")

        first = add_strategy_version(
            strategy=strategy,
            code="return []",
            created_by=self.owner,
        )
        second = add_strategy_version(strategy=strategy, code="return [1]")

        self.assertEqual(first.version, 1)
        self.assertEqual(second.version, 2)
        self.assertEqual(second.parameters, {})
        self.assertEqual(first.created_by, self.owner)
        self.assertEqual(list(strategy.versions.values_list("version", flat=True)), [2, 1])

    def test_add_strategy_version_numbers_each_strategy_separately(self):
        first = create_strategy(workspace=self.workspace, name="Momentum")
        second = create_strategy(workspace=self.workspace, name="Mean Reversion")
        add_strategy_version(strategy=first, code="return []")

        version = add_strategy_version(strategy=second, code="return []")

        self.assertEqual(version.version, 1)

    def test_add_strategy_version_rejects_empty_code(self):
        strategy = create_strategy(workspace=self.workspace, name="Momentum")

        with self.assertRaises(ValidationError) as ctx:
            add_strategy_version(strategy=strategy, code="   ")
        self.assertIn("code", ctx.exception.message_dict)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_add_strategy_version_rejects_non_object_parameters(self):
        strategy = create_strategy(workspace=self.workspace, name="Momentum")

        with self.assertRaises(ValidationError) as ctx:
            add_strategy_version(strategy=strategy, code="return []", parameters=[1, 2])
        self.assertIn("parameters", ctx.exception.message_dict)
        self.assertEqual(StrategyVersion.objects.count(), 0)

    def test_strategies_and_versions_are_scoped_to_workspace(self):
        other = make_workspace(self.owner, name="Second Desk", slug="second-desk")
        mine = create_strategy(workspace=self.workspace, name="Momentum")
        add_strategy_version(strategy=mine, code="return []")
        theirs = create_strategy(workspace=other, name="Carry")
        add_strategy_version(strategy=theirs, code="return [10]")

        self.assertEqual(list(Strategy.objects.filter(workspace=self.workspace)), [mine])
        self.assertEqual(
            list(StrategyVersion.objects.filter(strategy__workspace=self.workspace)),
            list(mine.versions.all()),
        )
        self.assertFalse(
            StrategyVersion.objects.filter(
                strategy__workspace=other, strategy=mine
            ).exists()
        )
