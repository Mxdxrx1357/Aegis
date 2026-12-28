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

# Fine-grained capabilities per role. A capability is only granted if it is
# listed for the role. Owner has every capability.
READ = "workspace.read"
WRITE = "workspace.write"
MANAGE_MEMBERS = "workspace.manage_members"
MANAGE_BILLING = "workspace.manage_billing"
MANAGE_SSO = "workspace.manage_sso"
MANAGE_SECRETS = "workspace.manage_secrets"
MANAGE_TOKENS = "workspace.manage_tokens"
MANAGE_BROKERS = "workspace.manage_brokers"
TRADE_PAPER = "trading.trade_paper"
TRADE_LIVE = "trading.trade_live"
RUN_BACKTESTS = "backtesting.run"
WRITE_STRATEGIES = "strategies.write"
MANAGE_REPORTS = "reporting.manage"

ALL_CAPABILITIES = (
    READ,
    WRITE,
    MANAGE_MEMBERS,
    MANAGE_BILLING,
    MANAGE_SSO,
    MANAGE_SECRETS,
    MANAGE_TOKENS,
    MANAGE_BROKERS,
    TRADE_PAPER,
    TRADE_LIVE,
    RUN_BACKTESTS,
    WRITE_STRATEGIES,
    MANAGE_REPORTS,
)

ROLE_CAPABILITIES = {
    Membership.Role.VIEWER: {READ},
    Membership.Role.MEMBER: {
        READ,
        WRITE,
        MANAGE_TOKENS,
        TRADE_PAPER,
        RUN_BACKTESTS,
        WRITE_STRATEGIES,
        MANAGE_REPORTS,
    },
    Membership.Role.ADMIN: {
        READ,
        WRITE,
        MANAGE_MEMBERS,
        MANAGE_SSO,
        MANAGE_SECRETS,
        MANAGE_TOKENS,
        MANAGE_BROKERS,
        TRADE_PAPER,
        TRADE_LIVE,
        RUN_BACKTESTS,
        WRITE_STRATEGIES,
        MANAGE_REPORTS,
    },
    Membership.Role.OWNER: set(ALL_CAPABILITIES),
}


def role_capabilities(role: str) -> list[str]:
    """Return the sorted capabilities granted to ``role``."""
    return sorted(ROLE_CAPABILITIES.get(role, set()))


def has_capability(membership: Membership, capability: str) -> bool:
    return capability in ROLE_CAPABILITIES.get(membership.role, set())


def require_capability(membership: Membership, capability: str) -> None:
    """Raise 403 when ``membership`` lacks ``capability``."""
    if not has_capability(membership, capability):
        raise PermissionDenied(
            f"Your role in this workspace cannot perform this action ({capability})."
        )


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
        raise PermissionDenied("Your role in this workspace is read-only.")


ADMIN_ROLES = {Membership.Role.OWNER, Membership.Role.ADMIN}


def require_admin_role(membership: Membership) -> None:
    """Raise 403 unless ``membership`` is an owner or admin."""
    if membership.role not in ADMIN_ROLES:
        raise PermissionDenied("Only workspace owners and admins can perform this action.")
