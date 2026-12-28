# 0073 - Atomic backup file writes

## Status

Accepted (Phase 11 - Reliability, security and disaster recovery).

## Context

``python manage.py backup_database --output <path>`` wrote the JSON dump
directly to the destination file. If the process was interrupted, the disk
filled up or serialization raised, the destination could be left as a truncated
JSON file, and a previous good backup stored at the same path was overwritten
before the new dump was complete. The command also let ``OSError`` escape as a
traceback instead of a management command error. A backup that looks present but
cannot be restored works against the Phase 11 storage-failure and restoration
requirements.

## Decision

1. **Write to a sibling temporary file, then rename it into place.**
   ``backup_database`` creates the dump with ``tempfile.mkstemp`` in the
   destination directory (same filesystem, so the final ``os.replace`` is
   atomic), serializes the models into that file, flushes and ``os.fsync``s it,
   and only then replaces the destination. Readers and operators see either the
   previous file or the complete new one, never a partial dump.
2. **Failures are reported and cleaned up.** An ``OSError`` while creating the
   directory, writing the temporary file or moving it into place (for example a
   full disk or an unwritable path) is turned into a ``CommandError`` with the
   destination and the system message. The temporary ``.partial`` file is
   removed in a ``finally`` block, and the previous backup at the destination is
   left untouched because the rename never happened.
3. **The command interface and file format do not change.** The same JSON
   list is written, ``verify_backup`` reads it the same way, and
   ``restore_drill`` / ``run_backup_restore_drill`` use the command as before
   (a failed drill now surfaces as a command error, which the scheduled job
   ledger records as a failed attempt).

## Consequences

- A failed backup never masquerades as a successful one, and an older backup
  at the same path survives a failed attempt to replace it.
- A backup written with ``--output`` to a directory the process cannot write
  to fails with a clear message and exit status 1 instead of a traceback.
- Tests cover a successful write with no leftover `.partial`` file, a
  simulated full disk during serialization leaving the previous backup intact,
  an unwritable destination path, and `verify_backup` rejecting missing,
  truncated, non-list and too-small backups.
- The PostgreSQL ``pg_dump`` recipe in the deployment guide is unchanged; when
  operators redirect it to a file, their shell controls the atomicity of that
  file write.
