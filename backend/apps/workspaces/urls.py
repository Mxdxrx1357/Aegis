from django.urls import path

from .views import (
    WorkspaceAuditExportView,
    WorkspaceBillingView,
    WorkspaceInvitationListCreateView,
    WorkspaceInvitationLookupView,
    WorkspaceInvitationRevokeView,
    WorkspaceInvitationAcceptView,
    WorkspaceListCreateView,
    WorkspaceMemberDetailView,
    WorkspaceMemberListView,
    WorkspaceNotificationSettingsView,
    WorkspaceSSOSettingsView,
    WorkspaceSecretRotationView,
    WorkspaceUsageView,
)

app_name = "workspaces"

urlpatterns = [
    path("", WorkspaceListCreateView.as_view(), name="list-create"),
    path(
        "<uuid:workspace_id>/notifications/",
        WorkspaceNotificationSettingsView.as_view(),
        name="workspace-notifications",
    ),
    path(
        "<uuid:workspace_id>/audit/export/",
        WorkspaceAuditExportView.as_view(),
        name="workspace-audit-export",
    ),
    path(
        "<uuid:workspace_id>/usage/",
        WorkspaceUsageView.as_view(),
        name="workspace-usage",
    ),
    path(
        "<uuid:workspace_id>/billing/",
        WorkspaceBillingView.as_view(),
        name="workspace-billing",
    ),
    path(
        "<uuid:workspace_id>/sso/",
        WorkspaceSSOSettingsView.as_view(),
        name="workspace-sso",
    ),
    path(
        "<uuid:workspace_id>/secrets/rotate/",
        WorkspaceSecretRotationView.as_view(),
        name="workspace-secret-rotation",
    ),
    path(
        "<uuid:workspace_id>/members/",
        WorkspaceMemberListView.as_view(),
        name="workspace-members",
    ),
    path(
        "<uuid:workspace_id>/members/<int:membership_id>/",
        WorkspaceMemberDetailView.as_view(),
        name="workspace-member-detail",
    ),
    path(
        "<uuid:workspace_id>/invitations/",
        WorkspaceInvitationListCreateView.as_view(),
        name="workspace-invitations",
    ),
    path(
        "<uuid:workspace_id>/invitations/<uuid:invitation_id>/",
        WorkspaceInvitationRevokeView.as_view(),
        name="workspace-invitation-revoke",
    ),
    path(
        "invitations/lookup/",
        WorkspaceInvitationLookupView.as_view(),
        name="workspace-invitation-lookup",
    ),
    path(
        "invitations/accept/",
        WorkspaceInvitationAcceptView.as_view(),
        name="workspace-invitation-accept",
    ),
]
