"""Model and service tests for workspace tenancy."""

import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.accounts.models import User
from apps.workspaces.models import AuditLog, Membership, Workspace
from apps.workspaces.services import add_member, create_workspace


def make_user(email: str = "owner@example.com") -> User:
    return User.objects.create_user(email=email, password="strong-password-123")


def make_workspace(owner: User, **overrides) -> Workspace:
    data = {
        "name": "Trading Desk",
        "slug": "trading-desk",
        "created_by": owner,
    }
    data.update(overrides)
    return Workspace.objects.create(**data)


class WorkspaceModelTests(TestCase):
    def setUp(self):
        self.owner = make_user()

    def test_defaults_and_uuid_primary_key(self):
        workspace = make_workspace(self.owner)

        self.assertIsInstance(workspace.id, uuid.UUID)
        self.assertTrue(workspace.is_active)
        self.assertIsNotNone(workspace.created_at)
        self.assertEqual(str(workspace), "Trading Desk")

    def test_slug_is_unique(self):
        make_workspace(self.owner, slug="desk")

        with self.assertRaises(IntegrityError), transaction.atomic():
            make_workspace(self.owner, name="Other Desk", slug="desk")

    def test_clean_sets_slug_from_name(self):
        workspace = Workspace(name="  Quant Research  ", created_by=self.owner)
        workspace.clean()

        self.assertEqual(workspace.name, "Quant Research")
        self.assertEqual(workspace.slug, "quant-research")

    def test_clean_rejects_empty_name(self):
        workspace = Workspace(name="   ", slug="x", created_by=self.owner)
        with self.assertRaises(ValidationError) as ctx:
            workspace.clean()
        self.assertIn("name", ctx.exception.message_dict)

    def test_database_rejects_empty_slug(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_workspace(self.owner, slug="")

    def test_deleting_owner_user_is_protected(self):
        make_workspace(self.owner)

        with self.assertRaises(ProtectedError):
            self.owner.delete()
        self.assertTrue(Workspace.objects.filter(created_by=self.owner).exists())

    def test_deleting_workspace_cascades_memberships_and_audit_logs(self):
        workspace = make_workspace(self.owner)
        Membership.objects.create(workspace=workspace, user=self.owner, role=Membership.Role.OWNER)
        AuditLog.objects.create(workspace=workspace, actor=self.owner, action="workspace.created")

        workspace.delete()

        self.assertEqual(Membership.objects.count(), 0)
        self.assertEqual(AuditLog.objects.count(), 0)
        # The owner user is not deleted.
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())


class MembershipModelTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.member = make_user("member@example.com")
        self.workspace = make_workspace(self.owner)

    def test_default_role_is_member(self):
        membership = Membership.objects.create(workspace=self.workspace, user=self.member)

        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertEqual(str(membership), "member@example.com @ Trading Desk (member)")

    def test_user_can_join_workspace_only_once(self):
        Membership.objects.create(workspace=self.workspace, user=self.member)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.create(workspace=self.workspace, user=self.member)

    def test_same_user_can_join_another_workspace(self):
        other = make_workspace(self.owner, name="Second Desk", slug="second-desk")
        Membership.objects.create(workspace=self.workspace, user=self.member)
        second = Membership.objects.create(workspace=other, user=self.member)

        self.assertEqual(self.member.memberships.count(), 2)
        self.assertEqual(second.workspace, other)

    def test_unknown_role_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.create(workspace=self.workspace, user=self.member, role="superuser")

    def test_deleting_member_user_removes_membership(self):
        Membership.objects.create(workspace=self.workspace, user=self.member)

        self.member.delete()

        self.assertEqual(self.workspace.memberships.count(), 0)
        self.assertTrue(Workspace.objects.filter(pk=self.workspace.pk).exists())


class AuditLogModelTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.workspace = make_workspace(self.owner)

    def test_create_audit_log(self):
        entry = AuditLog.objects.create(
            workspace=self.workspace,
            actor=self.owner,
            action="workspace.created",
            target_type="workspace",
            target_id=str(self.workspace.id),
            metadata={"source": "test"},
        )

        self.assertIsNotNone(entry.created_at)
        self.assertEqual(entry.metadata, {"source": "test"})
        self.assertEqual(str(entry), "workspace.created in Trading Desk")

    def test_actor_is_optional(self):
        entry = AuditLog.objects.create(workspace=self.workspace, action="system.tick")

        self.assertIsNone(entry.actor)
        self.assertEqual(entry.metadata, {})

    def test_deleting_actor_keeps_entry_with_null_actor(self):
        actor = make_user("auditor@example.com")
        entry = AuditLog.objects.create(
            workspace=self.workspace, actor=actor, action="note.added"
        )

        actor.delete()
        entry.refresh_from_db()

        self.assertIsNone(entry.actor)
        self.assertEqual(entry.action, "note.added")

    def test_database_rejects_empty_action(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditLog.objects.create(workspace=self.workspace, action="")

    def test_entries_ordered_newest_first(self):
        first = AuditLog.objects.create(workspace=self.workspace, action="first")
        second = AuditLog.objects.create(workspace=self.workspace, action="second")

        self.assertEqual(list(AuditLog.objects.all()), [second, first])


class WorkspaceServiceTests(TestCase):
    def setUp(self):
        self.owner = make_user()

    def test_create_workspace_adds_owner_membership(self):
        workspace = create_workspace(name="  My Desk  ", owner=self.owner)

        self.assertEqual(workspace.name, "My Desk")
        self.assertEqual(workspace.slug, "my-desk")
        self.assertEqual(workspace.created_by, self.owner)
        membership = Membership.objects.get(workspace=workspace, user=self.owner)
        self.assertEqual(membership.role, Membership.Role.OWNER)

    def test_create_workspace_makes_slug_unique(self):
        first = create_workspace(name="My Desk", owner=self.owner)
        second = create_workspace(name="My Desk", owner=self.owner)

        self.assertEqual(first.slug, "my-desk")
        self.assertEqual(second.slug, "my-desk-2")

    def test_create_workspace_rejects_empty_name(self):
        with self.assertRaises(ValidationError) as ctx:
            create_workspace(name="   ", owner=self.owner)
        self.assertIn("name", ctx.exception.message_dict)
        self.assertEqual(Workspace.objects.count(), 0)
        self.assertEqual(Membership.objects.count(), 0)

    def test_create_workspace_rejects_explicit_duplicate_slug(self):
        create_workspace(name="My Desk", owner=self.owner, slug="my-desk")

        with self.assertRaises(ValidationError) as ctx:
            create_workspace(name="Other Desk", owner=self.owner, slug="my-desk")
        self.assertIn("slug", ctx.exception.message_dict)
        self.assertEqual(Workspace.objects.count(), 1)

    def test_add_member_defaults_to_member_role(self):
        workspace = create_workspace(name="My Desk", owner=self.owner)
        user = make_user("member@example.com")

        membership = add_member(workspace=workspace, user=user)

        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertEqual(workspace.memberships.count(), 2)

    def test_add_member_rejects_duplicate_membership(self):
        workspace = create_workspace(name="My Desk", owner=self.owner)

        with self.assertRaises(ValidationError) as ctx:
            add_member(workspace=workspace, user=self.owner)
        self.assertIn("user", ctx.exception.message_dict)

    def test_add_member_rejects_unknown_role(self):
        workspace = create_workspace(name="My Desk", owner=self.owner)
        user = make_user("member@example.com")

        with self.assertRaises(ValidationError) as ctx:
            add_member(workspace=workspace, user=user, role="root")
        self.assertIn("role", ctx.exception.message_dict)

    def test_services_record_audit_events(self):
        workspace = create_workspace(name="My Desk", owner=self.owner)
        user = make_user("member@example.com")
        membership = add_member(workspace=workspace, user=user, role=Membership.Role.ADMIN)

        entries = list(AuditLog.objects.filter(workspace=workspace).order_by("id"))
        self.assertEqual([entry.action for entry in entries], [
            "workspace.created",
            "workspace.member_added",
        ])
        self.assertEqual(entries[0].actor, self.owner)
        self.assertEqual(entries[1].target_id, str(membership.id))
        self.assertEqual(entries[1].metadata, {"user_id": str(user.id), "role": "admin"})
