"""Workspace business rules.

Views and other apps call these functions. They keep the models and the
membership rules together in one place.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils.text import slugify

from apps.accounts.models import User

from .models import AuditLog, Membership, Workspace


def record_audit_event(
    *,
    workspace: Workspace,
    action: str,
    actor: User | None = None,
    target_type: str = "",
    target_id: str = "",
    metadata: dict | None = None,
) -> AuditLog:
    """Append one audit event to ``workspace``.

    Callers record important events, for example ``workspace.created`` or
    ``backtest.completed``. ``actor`` is the user who caused the event, or
    ``None`` for system events.
    """
    action = (action or "").strip()
    if not action:
        raise ValidationError({"action": "Audit action cannot be empty."})
    return AuditLog.objects.create(
        workspace=workspace,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata or {},
    )


def _unique_slug(base: str) -> str:
    """Return a slug that no workspace uses yet. Append -2, -3, ... if needed."""
    base = base[:58] or "workspace"
    candidate = base
    suffix = 2
    while Workspace.objects.filter(slug=candidate).exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_workspace(*, name: str, owner: User, slug: str | None = None) -> Workspace:
    """Create a workspace and make ``owner`` its OWNER member.

    Both rows are written in one transaction. If ``slug`` is empty, a unique
    slug is built from ``name``. If the given slug is already in use, a
    ``ValidationError`` is raised.
    """
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Workspace name cannot be empty."})

    if slug:
        slug = slugify(slug)
        if Workspace.objects.filter(slug=slug).exists():
            raise ValidationError({"slug": "This slug is already in use."})
    else:
        slug = _unique_slug(slugify(name))

    with transaction.atomic():
        workspace = Workspace.objects.create(name=name, slug=slug, created_by=owner)
        Membership.objects.create(
            workspace=workspace,
            user=owner,
            role=Membership.Role.OWNER,
        )
        record_audit_event(
            workspace=workspace,
            action="workspace.created",
            actor=owner,
            target_type="workspace",
            target_id=str(workspace.id),
        )
    return workspace


def add_member(*, workspace: Workspace, user: User, role: str = Membership.Role.MEMBER) -> Membership:
    """Add ``user`` to ``workspace`` with ``role``.

    A user can belong to a workspace only once. A duplicate membership raises
    ``ValidationError``.
    """
    if role not in Membership.Role.values:
        raise ValidationError({"role": "Unknown role."})
    try:
        with transaction.atomic():
            membership = Membership.objects.create(workspace=workspace, user=user, role=role)
            record_audit_event(
                workspace=workspace,
                action="workspace.member_added",
                actor=user,
                target_type="membership",
                target_id=str(membership.id),
                metadata={"user_id": str(user.id), "role": role},
            )
            return membership
    except IntegrityError as exc:
        raise ValidationError({"user": "User is already a member of this workspace."}) from exc
