"""Strategy business rules.

Views and other apps call these functions. Strategies are scoped to a
workspace. Versions are created only through ``add_strategy_version`` so the
version number is always the next number for that strategy.
"""

import hashlib
import json
from difflib import unified_diff

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.workspaces.models import Membership, Workspace
from apps.workspaces.services import record_audit_event

from .models import Strategy, StrategyVersion, StrategyVersionApproval
from .templates import get_template


def clone_strategy_from_template(
    *,
    workspace: Workspace,
    template_id: str,
    name: str,
    created_by=None,
) -> Strategy:
    """Create a strategy in ``workspace`` from a built-in template.

    The template's code and parameters become version 1 of the new strategy.
    An unknown template or a duplicate name raises ``ValidationError``.
    """
    template = get_template(template_id)
    if template is None:
        raise ValidationError({"template_id": "Unknown strategy template."})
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
            description=template["description"],
            created_by=created_by,
        )
        add_strategy_version(
            strategy=strategy,
            code=template["code"],
            parameters=dict(template["parameters"]),
            created_by=created_by,
        )
        record_audit_event(
            workspace=workspace,
            action="strategy.created_from_template",
            actor=created_by,
            target_type="strategy",
            target_id=str(strategy.id),
            metadata={"name": strategy.name, "template_id": template_id},
        )
    return strategy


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

def diff_strategy_versions(left: StrategyVersion, right: StrategyVersion) -> dict:
    """Return a structured diff between two strategy versions."""
    import difflib

    code_diff = list(
        difflib.unified_diff(
            left.code.splitlines(),
            right.code.splitlines(),
            fromfile=f"v{left.version}",
            tofile=f"v{right.version}",
            lineterm="",
        )
    )
    left_params = left.parameters or {}
    right_params = right.parameters or {}
    added = {k: right_params[k] for k in right_params if k not in left_params}
    removed = {k: left_params[k] for k in left_params if k not in right_params}
    changed = {
        k: {"from": left_params[k], "to": right_params[k]}
        for k in left_params
        if k in right_params and left_params[k] != right_params[k]
    }
    return {
        "code_changed": left.code != right.code,
        "code_diff": "\n".join(code_diff),
        "parameters_changed": bool(added or removed or changed),
        "parameters_added": added,
        "parameters_removed": removed,
        "parameters_changed_detail": changed,
    }


def rollback_strategy_version(
    target_version: StrategyVersion, *, created_by=None
) -> StrategyVersion:
    """Create a new version that restores ``target_version``'s code and params."""
    return add_strategy_version(
        strategy=target_version.strategy,
        code=target_version.code,
        parameters=dict(target_version.parameters or {}),
        created_by=created_by,
    )


def version_breaking_changes(
    new_version: StrategyVersion, base_version: StrategyVersion | None
) -> list[str]:
    """Return human-readable breaking changes between two versions."""
    if base_version is None:
        return []
    changes: list[str] = []
    if new_version.code != base_version.code:
        changes.append("Strategy code changed.")
    old_params = base_version.parameters or {}
    new_params = new_version.parameters or {}
    for key in old_params:
        if key not in new_params:
            changes.append(f"Parameter '{key}' was removed.")
        elif type(old_params[key]) is not type(new_params[key]):
            changes.append(
                f"Parameter '{key}' changed type from "
                f"{type(old_params[key]).__name__} to "
                f"{type(new_params[key]).__name__}."
            )
    return changes


def version_rollback_impact(version: StrategyVersion) -> dict:
    """Count records that depend on one strategy version."""
    from apps.backtesting.models import BacktestRun
    from apps.brokers.models import BrokerStrategyLink
    from apps.paper_trading.models import PaperStrategyLink
    from apps.workspaces.models import Alert

    backtest_count = BacktestRun.objects.filter(strategy_version=version).count()
    paper_link_count = PaperStrategyLink.objects.filter(
        strategy_version=version
    ).count()
    broker_link_count = BrokerStrategyLink.objects.filter(
        strategy_version=version
    ).count()
    alert_count = Alert.objects.filter(source_id=str(version.id)).count()
    # Compare against the strategy's latest version to surface breaking changes.
    latest = (
        version.strategy.versions.exclude(pk=version.pk)
        .order_by("-version")
        .first()
    )
    breaking = version_breaking_changes(version, latest)
    return {
        "version_id": str(version.id),
        "backtest_runs": backtest_count,
        "paper_strategy_links": paper_link_count,
        "broker_strategy_links": broker_link_count,
        "alerts": alert_count,
        "total": backtest_count
        + paper_link_count
        + broker_link_count
        + alert_count,
        "breaking_changes": breaking,
        "has_breaking_changes": bool(breaking),
    }


def _parameter_field_type(value) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "json"


def version_parameter_schema(version: StrategyVersion) -> dict:
    """Return typed parameter fields with defaults for one strategy version."""
    parameters = version.parameters if isinstance(version.parameters, dict) else {}
    fields = []
    for name, default in parameters.items():
        fields.append(
            {
                "name": str(name),
                "type": _parameter_field_type(default),
                "default": default,
                "required": False,
            }
        )
    return {
        "strategy_id": str(version.strategy_id),
        "version_id": str(version.id),
        "fields": fields,
    }


def version_content_hash(version: StrategyVersion) -> str:
    payload = {
        "code": version.code,
        "parameters": version.parameters,
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _approval(version: StrategyVersion) -> StrategyVersionApproval | None:
    # Query the row so a version instance with a cached relation stays correct
    # right after a request or approval changes the approval state.
    return StrategyVersionApproval.objects.filter(strategy_version=version).first()


def version_live_approval_status(version: StrategyVersion) -> str:
    approval = _approval(version)
    return approval.status if approval is not None else "not_requested"


def request_version_live_approval(version: StrategyVersion, actor=None) -> StrategyVersionApproval:
    if actor is None:
        raise ValidationError({"detail": "An actor is required."})
    digest = version_content_hash(version)
    now = timezone.now()
    with transaction.atomic():
        # Lock the immutable version row so concurrent requests serialize.
        StrategyVersion.objects.select_for_update().get(pk=version.pk)
        approval, _ = StrategyVersionApproval.objects.get_or_create(
            strategy_version=version,
            defaults={
                "status": StrategyVersionApproval.Status.PENDING,
                "content_hash": digest,
                "requested_by": actor,
                "requested_at": now,
            },
        )
        approval.status = StrategyVersionApproval.Status.PENDING
        approval.content_hash = digest
        approval.requested_by = actor
        approval.requested_at = now
        approval.approved_by = None
        approval.approved_at = None
        approval.rejection_reason = ""
        approval.save()
        from .stream import notify_approval_changed

        notify_approval_changed(version.id)
        record_audit_event(
            workspace=version.strategy.workspace,
            action="strategy.version_live_approval_requested",
            actor=actor,
            target_type="strategy_version",
            target_id=str(version.id),
            metadata={
                "strategy_id": str(version.strategy_id),
                "version": version.version,
                "content_hash": digest,
            },
        )
    return approval


def approve_version_live_approval(
    version: StrategyVersion, actor=None, *, confirm_review: bool = False
) -> StrategyVersionApproval:
    if actor is None:
        raise ValidationError({"detail": "An actor is required."})
    if not confirm_review:
        raise ValidationError({"confirm_review": "Confirm that you reviewed this version diff."})
    with transaction.atomic():
        approval = (
            StrategyVersionApproval.objects.select_for_update()
            .filter(strategy_version=version)
            .first()
        )
        if not Membership.objects.filter(
            workspace=version.strategy.workspace,
            user=actor,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN],
        ).exists():
            raise ValidationError(
                {"detail": "Approver must be a workspace owner or admin."}
            )
        if approval is None or approval.status != StrategyVersionApproval.Status.PENDING:
            raise ValidationError(
                {"detail": "Live approval must be pending before it can be approved."}
            )
        if approval.requested_by_id is not None and approval.requested_by_id == actor.id:
            raise ValidationError(
                {"detail": "A different workspace member must approve this strategy version."}
            )
        if version.created_by_id is not None and version.created_by_id == actor.id:
            raise ValidationError(
                {"detail": "The version creator cannot approve their own strategy version."}
            )
        now = timezone.now()
        digest = version_content_hash(version)
        approval.status = StrategyVersionApproval.Status.APPROVED
        approval.content_hash = digest
        approval.approved_by = actor
        approval.approved_at = now
        approval.rejection_reason = ""
        approval.save()
        from .stream import notify_approval_changed

        notify_approval_changed(version.id)
        record_audit_event(
            workspace=version.strategy.workspace,
            action="strategy.version_live_approval_granted",
            actor=actor,
            target_type="strategy_version",
            target_id=str(version.id),
            metadata={
                "strategy_id": str(version.strategy_id),
                "version": version.version,
                "content_hash": digest,
            },
        )
    return approval


def reject_version_live_approval(
    version: StrategyVersion, actor=None, *, reason: str = ""
) -> StrategyVersionApproval:
    if actor is None:
        raise ValidationError({"detail": "An actor is required."})
    with transaction.atomic():
        approval = (
            StrategyVersionApproval.objects.select_for_update()
            .filter(strategy_version=version)
            .first()
        )
        if approval is None or approval.status != StrategyVersionApproval.Status.PENDING:
            raise ValidationError(
                {"detail": "Live approval must be pending before it can be rejected."}
            )
        approval.status = StrategyVersionApproval.Status.REJECTED
        approval.approved_by = None
        approval.approved_at = None
        approval.rejection_reason = (reason or "").strip()[:1000]
        approval.save()
        from .stream import notify_approval_changed

        notify_approval_changed(version.id)
        record_audit_event(
            workspace=version.strategy.workspace,
            action="strategy.version_live_approval_rejected",
            actor=actor,
            target_type="strategy_version",
            target_id=str(version.id),
            metadata={
                "strategy_id": str(version.strategy_id),
                "version": version.version,
                "reason": approval.rejection_reason,
            },
        )
    return approval


def require_live_version_approval(version: StrategyVersion) -> None:
    if not getattr(settings, "STRATEGY_REQUIRE_LIVE_APPROVAL", True):
        return
    approval = _approval(version)
    digest = version_content_hash(version)
    if (
        approval is None
        or approval.status != StrategyVersionApproval.Status.APPROVED
        or approval.approved_by_id is None
        or approval.content_hash != digest
    ):
        raise ValidationError(
            {"strategy_version": "This strategy version needs live approval by a second workspace member."}
        )


def build_version_diff(version: StrategyVersion, base: StrategyVersion | None) -> dict:
    if base is None:
        base_code = ""
        base_parameters = {}
        base_label = "none"
        base_version = None
        base_id = None
    else:
        base_code = base.code
        base_parameters = base.parameters or {}
        base_label = f"v{base.version}"
        base_version = base.version
        base_id = str(base.id)
    code_diff = "".join(
        unified_diff(
            base_code.splitlines(keepends=True),
            version.code.splitlines(keepends=True),
            fromfile=base_label,
            tofile=f"v{version.version}",
            lineterm="",
        )
    )
    base_params_text = json.dumps(base_parameters, sort_keys=True, indent=2) + "\n"
    next_params_text = json.dumps(version.parameters or {}, sort_keys=True, indent=2) + "\n"
    params_diff = "".join(
        unified_diff(
            base_params_text.splitlines(keepends=True),
            next_params_text.splitlines(keepends=True),
            fromfile=f"{base_label} parameters",
            tofile=f"v{version.version} parameters",
            lineterm="",
        )
    )
    added = sum(1 for line in code_diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in code_diff.splitlines() if line.startswith("-") and not line.startswith("---"))
    return {
        "version": {
            "id": str(version.id),
            "version": version.version,
            "content_hash": version_content_hash(version),
        },
        "against": {
            "id": base_id,
            "version": base_version,
            "content_hash": version_content_hash(base) if base is not None else None,
        },
        "code_changed": code_diff != "",
        "parameters_changed": base_parameters != (version.parameters or {}),
        "code_diff": code_diff,
        "parameters_diff": params_diff,
        "summary": f"{added} line(s) added, {removed} line(s) removed",
    }


def share_strategy(
    *,
    source_workspace: Workspace,
    strategy_id: str,
    target_workspace: Workspace,
    actor=None,
) -> Strategy:
    """Clone a strategy and its latest version into ``target_workspace``.

    The new strategy name is suffixed when the target already has that name.
    Raises ``ValidationError`` when the source strategy does not exist.
    """
    source = Strategy.objects.filter(
        workspace=source_workspace, pk=strategy_id
    ).first()
    if source is None:
        raise ValidationError({"strategy_id": "Strategy not found."})
    latest = source.versions.order_by("-version").first()
    name = source.name
    if Strategy.objects.filter(workspace=target_workspace, name=name).exists():
        name = f"{name} (shared)"
        counter = 2
        while Strategy.objects.filter(workspace=target_workspace, name=name).exists():
            name = f"{source.name} (shared {counter})"
            counter += 1
    with transaction.atomic():
        strategy = Strategy.objects.create(
            workspace=target_workspace,
            name=name,
            description=source.description,
            created_by=actor,
        )
        if latest is not None:
            StrategyVersion.objects.create(
                strategy=strategy,
                version=1,
                code=latest.code,
                parameters=latest.parameters,
                created_by=actor,
            )
        record_audit_event(
            workspace=target_workspace,
            action="strategy.shared",
            actor=actor,
            target_type="strategy",
            target_id=str(strategy.id),
            metadata={
                "source_workspace_id": str(source_workspace.id),
                "source_strategy_id": str(source.id),
            },
        )
    return strategy
