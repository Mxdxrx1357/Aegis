"""Strategy business rules.

Views and other apps call these functions. Strategies are scoped to a
workspace. Versions are created only through ``add_strategy_version`` so the
version number is always the next number for that strategy.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from apps.workspaces.models import Workspace
from apps.workspaces.services import record_audit_event

from .models import Strategy, StrategyVersion


def create_strategy(
    *,
    workspace: Workspace,
    name: str,
    description: str = "",
    created_by=None,
) -> Strategy:
    """Create a strategy in ``workspace``.

    A strategy name is unique inside one workspace. The same name is allowed
    in another workspace. Empty or duplicate names raise ``ValidationError``.
    """
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Strategy name cannot be empty."})
    if Strategy.objects.filter(workspace=workspace, name=name).exists():
        raise ValidationError(
            {"name": "A strategy with this name already exists in this workspace."}
        )
    with transaction.atomic():
        strategy = Strategy.objects.create(
            workspace=workspace,
            name=name,
            description=(description or "").strip(),
            created_by=created_by,
        )
        record_audit_event(
            workspace=workspace,
            action="strategy.created",
            actor=created_by,
            target_type="strategy",
            target_id=str(strategy.id),
            metadata={"name": strategy.name},
        )
    return strategy


def add_strategy_version(
    *,
    strategy: Strategy,
    code: str,
    parameters: dict | None = None,
    created_by=None,
) -> StrategyVersion:
    """Add an immutable version to ``strategy``.

    The version number is one more than the current highest number for the
    strategy. Empty code or non-object parameters raise ``ValidationError``.
    """
    code = code or ""
    if not code.strip():
        raise ValidationError({"code": "Strategy code cannot be empty."})
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ValidationError({"parameters": "Parameters must be a JSON object."})

    with transaction.atomic():
        last_version = strategy.versions.aggregate(last=Max("version", default=0))["last"]
        version = StrategyVersion.objects.create(
            strategy=strategy,
            version=last_version + 1,
            code=code,
            parameters=parameters,
            created_by=created_by,
        )
        record_audit_event(
            workspace=strategy.workspace,
            action="strategy.version_added",
            actor=created_by,
            target_type="strategy_version",
            target_id=str(version.id),
            metadata={"strategy_id": str(strategy.id), "version": version.version},
        )
    return version
