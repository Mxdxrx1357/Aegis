# 0072 - Tamper-evident audit log hash chain

## Status

Accepted (Phase 11 - Reliability, security and disaster recovery).

## Context

``AuditLog`` is append-only in the application: the model refuses updates and
deletes, the admin has no change permission, and the API only lists and
exports rows. None of that stops someone with direct SQL access from editing
an action, changing metadata or removing the rows that record an inconvenient
event. The Phase 11 threat model (T-15) listed this as a residual risk and the
exit criteria ask for preserved data integrity and operational auditability.

## Decision

1. **Every workspace has its own hash chain.** New ``AuditLog`` fields:
   - ``sequence``: position in the workspace chain, starting at 1;
   - ``previous_hash``: ``entry_hash`` of the entry before it, empty for the
     first entry;
   - ``entry_hash``: SHA-256 of a canonical JSON array holding the workspace
     id, sequence, UTC timestamp with microseconds, actor id, action,
     target type, target id, canonically sorted metadata JSON and the
     previous hash.

   A unique constraint on ``(workspace, sequence)`` keeps positions distinct.
2. **The chain head lives outside the log table.** ``AuditChainState`` has one
   row per workspace with the newest ``sequence``, its ``entry_hash`` and
   ``pruned_through``. Because it is a separate row, truncating the newest
   audit rows is detectable, and a stale ``Workspace.save()`` cannot roll the
   anchor back.
3. **Appends are assigned by ``AuditLog.save()``.** Any new entry, whether from
   ``record_audit_event``, the admin or a direct ``AuditLog.objects.create``,
   locks its workspace row, reads the chain head, takes the next sequence,
   inserts, computes the hash from the stored fields and updates the row hash
   and the chain head in one transaction. Chain fields supplied by a caller
   are ignored. The workspace lock serializes concurrent appends in the same
   workspace so sequences stay unique and links stay linear.
4. **Retention pruning is an authorized prefix removal.**
   ``cleanup_old_audit_logs`` records the highest sequence it deletes in
   ``AuditChainState.pruned_through`` while holding the workspace lock. The
   verifier therefore expects the first stored entry to be
   ``pruned_through + 1``, and still flags any other missing row.
5. **``python manage.py verify_audit_chain``** (and
   ``apps.workspaces.audit_chain.verify_audit_chain``) walks every workspace
   chain and reports issue codes: ``hash_mismatch`` (content changed),
   ``broken_link`` (previous hash does not match), ``sequence_gap``,
   ``missing_entries`` (prefix missing beyond the pruned boundary, or all
   entries missing while the anchor still expects them), ``missing_tail``
   (anchor newer than the last stored row), ``unexpected_entry`` and
   ``anchor_mismatch``. It prints one line per issue and a summary, exits 1
   when any issue is found, and accepts ``--workspace <uuid>`` and ``--json``.
6. **Existing rows are backfilled** by data migration
   ``0030_audit_log_hash_chain``, which orders each workspace's rows by
   ``created_at`` and id, numbers them, and writes the same hash format the
   runtime uses. The format is duplicated in the migration because migrations
   must not import application code; a migration test migrates back to 0029,
   inserts legacy rows and checks they verify after migrating forward.

## Consequences

- Editing any retained audit row, deleting a middle row, deleting the newest
  rows or deleting more of the prefix than retention pruning recorded is
  reported by ``verify_audit_chain``.
- The chain is tamper-evident, not tamper-proof: someone who can write to both
  ``AuditLog`` and ``AuditChainState`` can recompute a consistent chain. The
  defence is detection by someone who holds a copy of the chain head or the
  exported log; keeping the anchor outside a database backup that includes
  both tables is not covered here. Signed exports remain a follow-up.
- Deleting a workspace still cascades its audit rows and chain state; the
  chain protects retained tenant history.
- Each audit insert now takes the workspace row lock and a few extra queries.
  Audit events already happen inside short request, worker and task
  transactions, so contention is per workspace and brief.
- A direct bulk ``QuerySet.update()`` or ``delete()`` bypasses the model's
  immutability guard; that is exactly what the verifier catches.
- Tests cover chaining order, independent workspace chains, direct model
  creates, system events, modification of action and metadata, deletion of
  middle, latest, prefix and all rows, retention pruning, command output,
  filters, JSON output, bad ids and the migration backfill.
