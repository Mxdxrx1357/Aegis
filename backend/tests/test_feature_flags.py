"""Focused tests for the feature flag helper."""

import os
from unittest import mock

from django.test import TestCase

from apps.workspaces.feature_flags import feature_enabled
from apps.workspaces.models import FeatureFlag


class FeatureFlagTests(TestCase):
    def test_env_flag_enables(self):
        with mock.patch.dict(os.environ, {"AEGIS_FEATURE_FLAGS": "beta"}):
            self.assertTrue(feature_enabled("beta"))

    def test_db_flag_disabled(self):
        FeatureFlag.objects.create(name="gamma", enabled=False)
        self.assertFalse(feature_enabled("gamma"))

    def test_db_flag_enabled_full_rollout(self):
        FeatureFlag.objects.create(name="delta", enabled=True, rollout_percentage=100)
        self.assertTrue(feature_enabled("delta"))

    def test_db_flag_zero_rollout(self):
        FeatureFlag.objects.create(name="epsilon", enabled=True, rollout_percentage=0)
        self.assertFalse(feature_enabled("epsilon"))

    def test_unknown_flag_false(self):
        self.assertFalse(feature_enabled("nope"))