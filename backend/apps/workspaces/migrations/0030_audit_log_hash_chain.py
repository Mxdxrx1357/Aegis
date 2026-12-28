# Generated for ADR 0072: tamper-evident audit log hash chain.

import hashlib
import json
from datetime import timezone as datetime_timezone

from django.db import migrations, models
import django.db.models.deletion


def _canonical_metadata(metadata) -> str:
    return json.dumps(
        metadata or {},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def _timestamp(created_at) -> str:
    if created_at.tzinfo is not None:
        created_at = created_at.astimezone(datetime_timezone.utc)
    return created_at.isoformat(timespec="microseconds")


def _entry_hash(
    *,
    workspace_id,
    sequence,
    created_at,
    actor_id,
    action,
    target_type,
    target_id,
    metadata,
    previous_hash,
) -> str:
    payload = json.dumps(
        [
            str(workspace_id),
            str(int(sequence)),
            _timestamp(created_at),
            "" if actor_id is None else str(actor_id),
            action or "",
            target_type or "",
            target_id or "",
            _canonical_metadata(metadata),
            previous_hash or "",
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def backfill_audit_chains(apps, schema_editor):
    """Place existing audit rows into a per-workspace hash chain."""
    AuditLog = apps.get_model("workspaces", "AuditLog")
    AuditChainState = apps.get_model("workspaces", "AuditChainState")
    Workspace = apps.get_model("workspaces", "Workspace")
    for workspace in Workspace.objects.all().iterator():
        entries = list(
            AuditLog.objects.filter(workspace_id=workspace.pk).order_by(
                "created_at", "id"
            )
        )
        if not entries:
            continue
        previous_hash = ""
        for sequence, entry in enumerate(entries, start=1):
            entry_hash = _entry_hash(
                workspace_id=entry.workspace_id,
                sequence=sequence,
                created_at=entry.created_at,
                actor_id=entry.actor_id,
                action=entry.action,
                target_type=entry.target_type,
                target_id=entry.target_id,
                metadata=entry.metadata,
                previous_hash=previous_hash,
            )
            AuditLog.objects.filter(pk=entry.pk).update(
                sequence=sequence,
                previous_hash=previous_hash,
                entry_hash=entry_hash,
            )
            previous_hash = entry_hash
        AuditChainState.objects.update_or_create(
            workspace_id=workspace.pk,
            defaults={
                "sequence": len(entries),
                "entry_hash": previous_hash,
                "pruned_through": 0,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("workspaces", "0029_scheduledjobrun"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuditChainState",
            fields=[
                (
                    "workspace",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="audit_chain_state",
                        serialize=False,
                        to="workspaces.workspace",
                    ),
                ),
                ("sequence", models.BigIntegerField(default=0)),
                ("entry_hash", models.CharField(blank=True, default="", max_length=64)),
                ("pruned_through", models.BigIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddField(
            model_name="auditlog",
            name="sequence",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="previous_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="entry_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.RunPython(backfill_audit_chains, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="auditlog",
            constraint=models.UniqueConstraint(
                fields=("workspace", "sequence"),
                name="audit_log_workspace_sequence_unique",
            ),
        ),
    ]
