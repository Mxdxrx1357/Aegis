"""Persisted per-version strategy state (ADR 0051).

Strategy code stays stateless inside the sandbox; a version may keep one
small JSON object between runs. Reads and writes happen here in Django, never
inside the sandbox. Every accepted write increments ``revision``, and a write
made against an older revision is rejected so overlapping runs cannot
overwrite newer state.
"""

from django.db import IntegrityError, transaction

from .models import StrategyState
from .runner import STATE_MAX_BYTES, validate_output_state


def load_state(version_id) -> tuple[dict, int]:
    """Return ``(state, revision)`` for a version; a missing row is empty."""
    row = StrategyState.objects.filter(strategy_version_id=version_id).first()
    if row is None:
        return {}, 0
    data = row.data if isinstance(row.data, dict) else {}
    return data, row.revision


def save_state(version_id, state, *, expected_revision: int) -> bool:
    """Save ``state`` when the stored revision still matches.

    Returns False when another run saved newer state (or a reset happened)
    after the caller loaded its snapshot. Returns True after an accepted save.
    """
    clean = validate_output_state(state)
    with transaction.atomic():
        row = (
            StrategyState.objects.select_for_update()
            .filter(strategy_version_id=version_id)
            .first()
        )
        if row is None:
            if expected_revision != 0:
                return False
            try:
                with transaction.atomic():
                    StrategyState.objects.create(
                        strategy_version_id=version_id,
                        data=clean,
                        revision=1,
                    )
            except IntegrityError:
                # Another run created the row first; its state is newer.
                return False
            return True
        if row.revision != expected_revision:
            return False
        row.data = clean
        row.revision = row.revision + 1
        row.save(update_fields=["data", "revision", "updated_at"])
        return True


def reset_state(version_id) -> bool:
    """Clear the stored state in a new revision.

    Returns whether there was stored state to clear. A row that already held
    an empty state still advances to a new revision, so an overlapping run
    holding the old revision cannot write into it.
    """
    with transaction.atomic():
        row = (
            StrategyState.objects.select_for_update()
            .filter(strategy_version_id=version_id)
            .first()
        )
        if row is None:
            return False
        had_state = bool(row.data)
        row.data = {}
        row.revision = row.revision + 1
        row.save(update_fields=["data", "revision", "updated_at"])
        return had_state


def state_snapshot(version_id) -> dict:
    """Return the API shape of a version's state, even when none was saved."""
    row = StrategyState.objects.filter(strategy_version_id=version_id).first()
    if row is None:
        return {
            "strategy_version_id": str(version_id),
            "state": {},
            "revision": 0,
            "updated_at": None,
            "max_bytes": STATE_MAX_BYTES,
        }
    return {
        "strategy_version_id": str(version_id),
        "state": row.data,
        "revision": row.revision,
        "updated_at": row.updated_at,
        "max_bytes": STATE_MAX_BYTES,
    }
