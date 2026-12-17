"""Workspace membership checks for workspace-scoped API views.

Views call these helpers with the caller and the workspace id from the URL.
A caller who is not a member gets a 404, so a workspace id from another tenant
does not reveal whether it exists. Viewers can read; owners, admins and
members can also change data.
"""

from rest_framework.exceptions import NotFound, PermissionDenied

from .models import Membership

WRITE_ROLES = {
    Membership.Role.OWNER,
    Membership.Role.ADMIN,
    Membership.Role.MEMBER,
}


def get_membership_or_404(user, workspace_id) -> Membership:
    """Return the caller's membership for ``workspace_id`` or raise 404."""
    membership = (
        Membership.objects.filter(user=user, workspace_id=workspace_id)
        .select_related("workspace")
        .first()
    )
    if membership is None:
        raise NotFound("Workspace not found.")
    return membership


def require_write_role(membership: Membership) -> None:
    """Raise 403 when ``membership`` has the read-only viewer role."""
    if membership.role not in WRITE_ROLES:
        raise PermissionDenied("Your role in this workspace cannot make changes.")
