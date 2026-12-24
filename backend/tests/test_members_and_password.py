"""Tests for workspace member management, invitations and password change."""

import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.workspaces.models import (
    AuditLog,
    Membership,
    WorkspaceInvitation,
)
from apps.workspaces.services import add_member, create_workspace


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    WORKSPACE_INVITATION_TTL_DAYS=7,
)
class MemberAndInvitationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com", password="Vault-9-River-2026!"
        )
        self.admin = User.objects.create_user(
            email="admin@example.com", password="Vault-9-River-2026!"
        )
        self.member = User.objects.create_user(
            email="member@example.com", password="Vault-9-River-2026!"
        )
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(
            workspace=self.workspace, user=self.admin, role=Membership.Role.ADMIN
        )
        add_member(
            workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER
        )
        self.client = APIClient()
        mail.outbox = []

    def url(self, suffix=""):
        return f"/api/v1/workspaces/{self.workspace.id}/{suffix}"

    def test_owner_invites_member_and_invited_user_accepts(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(
            self.url("invitations/"),
            {"email": "New.User@Example.com", "role": "admin"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["email"], "new.user@example.com")
        self.assertEqual(payload["role"], "admin")
        self.assertEqual(payload["status"], "pending")
        invitation = WorkspaceInvitation.objects.get(pk=payload["id"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["new.user@example.com"])
        token = re.search(r"token=([^\s]+)", mail.outbox[0].body).group(1)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.member_invited"
            ).exists()
        )

        lookup = APIClient().get(
            "/api/v1/workspaces/invitations/lookup/", {"token": token}
        )
        self.assertEqual(lookup.status_code, 200)
        self.assertEqual(lookup.json()["workspace_name"], "Desk")
        self.assertEqual(lookup.json()["role"], "admin")

        invited = User.objects.create_user(
            email="new.user@example.com", password="Vault-9-River-2026!"
        )
        wrong = APIClient()
        wrong.force_authenticate(user=self.member)
        denied = wrong.post(
            "/api/v1/workspaces/invitations/accept/",
            {"token": token},
            format="json",
        )
        self.assertEqual(denied.status_code, 400)

        invited_client = APIClient()
        invited_client.force_authenticate(user=invited)
        accepted = invited_client.post(
            "/api/v1/workspaces/invitations/accept/",
            {"token": token},
            format="json",
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertTrue(accepted.json()["joined"])
        self.assertEqual(accepted.json()["membership"]["role"], "admin")
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.accepted_at)
        self.assertEqual(invitation.accepted_by, invited)
        self.assertTrue(
            Membership.objects.filter(
                workspace=self.workspace, user=invited, role="admin"
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.member_joined"
            ).exists()
        )

        replay = invited_client.post(
            "/api/v1/workspaces/invitations/accept/",
            {"token": token},
            format="json",
        )
        self.assertEqual(replay.status_code, 400)

    def test_invitation_permissions_and_duplicate_member(self):
        self.client.force_authenticate(user=self.member)
        self.assertEqual(
            self.client.post(
                self.url("invitations/"),
                {"email": "friend@example.com", "role": "member"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                self.url("members/"),
                {"email": "friend@example.com", "role": "member"},
                format="json",
            ).status_code,
            405,
        )

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            self.url("invitations/"),
            {"email": "owner2@example.com", "role": "owner"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        duplicate = self.client.post(
            self.url("invitations/"),
            {"email": "member@example.com", "role": "member"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("already a member", str(duplicate.json()).lower())

    def test_pending_invitation_can_be_revoked_and_resend_replaces_it(self):
        self.client.force_authenticate(user=self.owner)
        first = self.client.post(
            self.url("invitations/"),
            {"email": "new@example.com", "role": "member"},
            format="json",
        ).json()
        second = self.client.post(
            self.url("invitations/"),
            {"email": "new@example.com", "role": "viewer"},
            format="json",
        ).json()
        self.assertEqual(
            WorkspaceInvitation.objects.filter(
                workspace=self.workspace, email="new@example.com"
            ).count(),
            1,
        )
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(mail.outbox), 2)

        pending = self.client.get(self.url("invitations/"))
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(len(pending.json()), 1)
        self.assertEqual(pending.json()[0]["role"], "viewer")
        revoked = self.client.delete(
            self.url(f"invitations/{second['id']}/")
        )
        self.assertEqual(revoked.status_code, 204)
        self.assertFalse(
            WorkspaceInvitation.objects.filter(pk=second["id"]).exists()
        )

    def test_expired_and_invalid_invitations_are_rejected(self):
        self.client.force_authenticate(user=self.owner)
        created = self.client.post(
            self.url("invitations/"),
            {"email": "late@example.com", "role": "member"},
            format="json",
        ).json()
        invitation = WorkspaceInvitation.objects.get(pk=created["id"])
        invitation.expires_at = timezone.now() - timedelta(minutes=1)
        invitation.save(update_fields=["expires_at"])
        token = re.search(r"token=([^\s]+)", mail.outbox[0].body).group(1)
        lookup = APIClient().get(
            "/api/v1/workspaces/invitations/lookup/", {"token": token}
        )
        self.assertEqual(lookup.status_code, 400)
        self.assertEqual(
            APIClient().get(
                "/api/v1/workspaces/invitations/lookup/", {"token": "wrong"}
            ).status_code,
            400,
        )

    def test_role_change_remove_and_last_owner_protection(self):
        owner_membership = Membership.objects.get(
            workspace=self.workspace, user=self.owner
        )
        member_membership = Membership.objects.get(
            workspace=self.workspace, user=self.member
        )
        self.client.force_authenticate(user=self.owner)
        listed = self.client.get(self.url("members/"))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 3)

        demote = self.client.patch(
            self.url(f"members/{owner_membership.id}/"),
            {"role": "admin"},
            format="json",
        )
        self.assertEqual(demote.status_code, 400)
        self.assertIn("at least one owner", str(demote.json()).lower())

        promote = self.client.patch(
            self.url(f"members/{member_membership.id}/"),
            {"role": "admin"},
            format="json",
        )
        self.assertEqual(promote.status_code, 200)
        self.assertEqual(promote.json()["role"], "admin")
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.member_role_changed"
            ).exists()
        )

        self.client.force_authenticate(user=self.admin)
        admin_client = APIClient()
        admin_client.force_authenticate(user=self.admin)
        cannot_edit_owner = admin_client.patch(
            self.url(f"members/{owner_membership.id}/"),
            {"role": "member"},
            format="json",
        )
        self.assertEqual(cannot_edit_owner.status_code, 403)
        cannot_remove_owner = admin_client.delete(
            self.url(f"members/{owner_membership.id}/")
        )
        self.assertEqual(cannot_remove_owner.status_code, 403)

        removed = admin_client.delete(
            self.url(f"members/{member_membership.id}/")
        )
        self.assertEqual(removed.status_code, 204)
        self.assertFalse(Membership.objects.filter(pk=member_membership.pk).exists())
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.member_removed"
            ).exists()
        )

        cannot_remove_last_owner = admin_client.delete(
            self.url(f"members/{owner_membership.id}/")
        )
        self.assertEqual(cannot_remove_last_owner.status_code, 403)


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="user@example.com", password="Vault-9-River-2026!"
        )
        self.client = APIClient()
        self.client.force_login(self.user)

    def test_password_change_checks_current_password_and_policy(self):
        url = "/api/v1/auth/password/change/"
        wrong = self.client.post(
            url,
            {
                "current_password": "Wrong-Password-99!",
                "new_password": "Another-Strong-2026!",
            },
            format="json",
        )
        self.assertEqual(wrong.status_code, 400)
        self.assertIn("current_password", wrong.json())

        weak = self.client.post(
            url,
            {"current_password": "Vault-9-River-2026!", "new_password": "12345678"},
            format="json",
        )
        self.assertEqual(weak.status_code, 400)
        self.assertIn("new_password", weak.json())

        changed = self.client.post(
            url,
            {
                "current_password": "Vault-9-River-2026!",
                "new_password": "Another-Strong-2026!",
            },
            format="json",
        )
        self.assertEqual(changed.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Another-Strong-2026!"))
        me = self.client.get("/api/v1/auth/me/")
        self.assertEqual(me.status_code, 200)

    def test_password_change_requires_login(self):
        response = APIClient().post(
            "/api/v1/auth/password/change/",
            {
                "current_password": "Vault-9-River-2026!",
                "new_password": "Another-Strong-2026!",
            },
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))
