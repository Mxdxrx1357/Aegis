"""Helpers for checking feature flags (DB-backed with env fallback)."""

import os
import uuid

from django.conf import settings


def feature_enabled(name: str, *, user_id=None) -> bool:
    """Return True if the named feature flag is on for the given user."""
    env_flags = {
        item.strip()
        for item in os.environ.get("AEGIS_FEATURE_FLAGS", "").split(",")
        if item.strip()
    }
    if name in env_flags:
        return True
    try:
        from .models import FeatureFlag

        flag = FeatureFlag.objects.filter(name=name).first()
    except Exception:  # pragma: no cover - DB not ready
        return False
    if flag is None:
        return False
    if not flag.enabled:
        return False
    if flag.rollout_percentage >= 100:
        return True
    if flag.rollout_percentage <= 0:
        return False
    if user_id is None:
        return False
    # Deterministic bucket by user id.
    bucket = int(uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}:{user_id}").int % 100)
    return bucket < flag.rollout_percentage