"""Tamper-evident hash chain for workspace audit entries (ADR 0072).

Every workspace has its own chain. Each ``AuditLog`` row stores its position
(``sequence``), the hash of the row before it (``previous_hash``) and its own
``entry_hash``, which is a SHA-256 digest of the row's content and the previous
hash. The newest sequence and hash are also kept in ``AuditChainState``,
outside the log table, so truncating the newest rows is detectable.

Rows written before the chain existed are given sequence numbers and hashes by
the data migration in ``0030_audit_log_hash_chain``.
"""

import hashlib
import json
from datetime import datetime
from datetime import timezone as datetime_timezone


def canonical_audit_metadata(metadata) -> str:
    """Return a stable JSON string for audit metadata."""
    return json.dumps(
        metadata or {},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def _audit_timestamp(created_at) -> str:
    if isinstance(created_at, datetime):
        if created_at.tzinfo is not None:
            created_at = created_at.astimezone(datetime_timezone.utc)
        return created_at.isoformat(timespec="microseconds")
    return str(created_at or "")


def compute_audit_entry_hash(
    *,
    workspace_id,
    sequence: int,
    created_at,
    actor_id,
    action: str,
    target_type: str,
    target_id: str,
    metadata,
    previous_hash: str,
) -> str:
    """Hash one audit entry and its link to the previous entry.

    The migration that adds the chain repeats this function with historical
    models; keep the two in step. Changing the payload format would break
    verification of every stored entry.
    """
    payload = json.dumps(
        [
            str(workspace_id),
            str(int(sequence)),
            _audit_timestamp(created_at),
            "" if actor_id is None else str(actor_id),
            action or "",
            target_type or "",
            target_id or "",
            canonical_audit_metadata(metadata),
            previous_hash or "",
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _issue(workspace_id, code: str, detail: str, sequence=None) -> dict:
    return {
        "workspace_id": str(workspace_id),
        "sequence": sequence,
        "code": code,
        "detail": detail,
    }


def _verify_workspace_chain(workspace, AuditLog, AuditChainState) -> dict:
    state = AuditChainState.objects.filter(workspace_id=workspace.pk).first()
    anchor_sequence = int(state.sequence) if state else 0
    anchor_hash = (state.entry_hash if state else "") or ""
    pruned_through = int(state.pruned_through) if state else 0
    issues = []
    entries = 0
    previous = None
    last = None
    first_expected = pruned_through + 1

    queryset = (
        AuditLog.objects.filter(workspace_id=workspace.pk)
        .order_by("sequence", "id")
    )
    for entry in queryset.iterator():
        entries += 1
        last = entry
        computed = compute_audit_entry_hash(
            workspace_id=entry.workspace_id,
            sequence=entry.sequence,
            created_at=entry.created_at,
            actor_id=entry.actor_id,
            action=entry.action,
            target_type=entry.target_type,
            target_id=entry.target_id,
            metadata=entry.metadata,
            previous_hash=entry.previous_hash,
        )
        if entry.entry_hash != computed:
            issues.append(
                _issue(
                    workspace.pk,
                    "hash_mismatch",
                    f"Entry {entry.sequence} content does not match its stored hash.",
                    entry.sequence,
                )
            )
        if previous is None:
            if entry.sequence != first_expected:
                if entry.sequence < first_expected:
                    issues.append(
                        _issue(
                            workspace.pk,
                            "unexpected_entry",
                            f"First stored entry has sequence {entry.sequence}; "
                            f"expected {first_expected} after pruned entries.",
                            entry.sequence,
                        )
                    )
                else:
                    issues.append(
                        _issue(
                            workspace.pk,
                            "missing_entries",
                            f"First stored entry has sequence {entry.sequence}; "
                            f"expected {first_expected}.",
                            entry.sequence,
                        )
                    )
            if entry.sequence == 1 and entry.previous_hash:
                issues.append(
                    _issue(
                        workspace.pk,
                        "broken_link",
                        "First entry must not link to a previous hash.",
                        entry.sequence,
                    )
                )
        else:
            if entry.sequence != previous.sequence + 1:
                issues.append(
                    _issue(
                        workspace.pk,
                        "sequence_gap",
                        f"Entry {entry.sequence} follows sequence {previous.sequence}.",
                        entry.sequence,
                    )
                )
            if entry.previous_hash != previous.entry_hash:
                issues.append(
                    _issue(
                        workspace.pk,
                        "broken_link",
                        f"Entry {entry.sequence} does not link to entry "
                        f"{previous.sequence}.",
                        entry.sequence,
                    )
                )
        previous = entry

    if last is None:
        if anchor_sequence < pruned_through:
            issues.append(
                _issue(
                    workspace.pk,
                    "anchor_mismatch",
                    f"Chain anchor is sequence {anchor_sequence}, behind the "
                    f"pruned boundary {pruned_through}.",
                    anchor_sequence,
                )
            )
        elif anchor_sequence != pruned_through:
            issues.append(
                _issue(
                    workspace.pk,
                    "missing_entries",
                    f"Chain anchor expects entries through sequence "
                    f"{anchor_sequence}, but no audit entries are stored.",
                    anchor_sequence,
                )
            )
    elif anchor_sequence == 0:
        issues.append(
            _issue(
                workspace.pk,
                "anchor_mismatch",
                "Audit entries exist but the workspace has no chain state.",
                last.sequence,
            )
        )
    elif last.sequence != anchor_sequence or last.entry_hash != anchor_hash:
        code = "missing_tail" if last.sequence < anchor_sequence else "anchor_mismatch"
        issues.append(
            _issue(
                workspace.pk,
                code,
                f"Last stored entry is sequence {last.sequence}, but the chain "
                f"anchor is sequence {anchor_sequence}.",
                anchor_sequence,
            )
        )
    return {"entries": entries, "issues": issues}


def verify_audit_chain(*, workspace=None) -> dict:
    """Check every workspace audit hash chain and return a report.

    ``workspace`` limits the check to one workspace (an instance or primary
    key). The report has ``workspaces``, ``entries``, ``ok`` and ``issues``;
    each issue names the workspace, the entry sequence and a stable code:
    ``hash_mismatch``, ``broken_link``, ``sequence_gap``,
    ``missing_entries``, ``missing_tail``, ``unexpected_entry`` or
    ``anchor_mismatch``. The check is read-only.
    """
    from .models import AuditChainState, AuditLog, Workspace

    workspaces = Workspace.objects.all().order_by("created_at", "id")
    if workspace is not None:
        workspaces = workspaces.filter(pk=getattr(workspace, "pk", workspace))
    report = {"workspaces": 0, "entries": 0, "ok": True, "issues": []}
    for item in workspaces.iterator():
        report["workspaces"] += 1
        result = _verify_workspace_chain(item, AuditLog, AuditChainState)
        report["entries"] += result["entries"]
        report["issues"].extend(result["issues"])
    report["ok"] = not report["issues"]
    return report
