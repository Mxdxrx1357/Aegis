"""Real concurrency tests for live approval workflows.

These tests use ``TransactionTestCase`` so each worker thread can commit and
observe the other worker's result.
"""

import time
import threading

from django.db import OperationalError

from django.core.exceptions import ValidationError
from django.test import TransactionTestCase, override_settings

from apps.accounts.models import User
from apps.brokers.models import BrokerConnection
from apps.brokers.services import (
    approve_live_approval,
    create_broker_connection,
    request_live_approval,
)
from apps.strategies.models import StrategyVersion
from apps.strategies.services import (
    add_strategy_version,
    approve_version_live_approval,
    create_strategy,
    request_version_live_approval,
)
from apps.workspaces.services import add_member, create_workspace


@override_settings(
    ALLOW_LIVE_TRADING=True,
    BROKER_REQUIRE_LIVE_APPROVAL=True,
    STRATEGY_REQUIRE_LIVE_APPROVAL=True,
)
class ConcurrentLiveApprovalTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.approver_a = User.objects.create_user(email="approver-a@example.com")
        self.approver_b = User.objects.create_user(email="approver-b@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(
            workspace=self.workspace,
            user=self.approver_a,
            role="admin",
        )
        add_member(
            workspace=self.workspace,
            user=self.approver_b,
            role="admin",
        )

    def _run_two(self, target, *args_list):
        barrier = threading.Barrier(2)
        results = []

        def worker(actor, extra):
            barrier.wait()
            for _ in range(100):
                try:
                    target(actor, extra)
                    results.append("ok")
                    return
                except OperationalError:
                    time.sleep(0.01)
                    continue
                except Exception as exc:  # noqa: BLE001 - assert outcome only.
                    results.append(f"fail:{exc}")
                    return
            results.append("fail:database remained locked")

        threads = [
            threading.Thread(target=worker, args=(actor, extra))
            for actor, extra in args_list
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def test_broker_live_approval_allows_only_one_concurrent_approver(self):
        connection = create_broker_connection(
            workspace=self.workspace,
            name="Live",
            provider="simulated",
            mode=BrokerConnection.MODE_LIVE,
            credentials={"starting_cash": "1000"},
            actor=self.owner,
        )
        request_live_approval(connection, actor=self.owner)

        def approve(actor, _extra):
            approve_live_approval(
                BrokerConnection.objects.get(pk=connection.pk),
                actor,
                accept_risk=True,
            )

        results = self._run_two(
            approve,
            (self.approver_a, None),
            (self.approver_b, None),
        )
        self.assertEqual(sum(1 for result in results if result == "ok"), 1, results)
        self.assertEqual(
            sum(1 for result in results if result.startswith("fail")), 1, results
        )

        connection.refresh_from_db()
        self.assertEqual(connection.live_approval_status, "approved")
        self.assertIn(
            connection.live_approved_by_id,
            {self.approver_a.id, self.approver_b.id},
        )

    def test_strategy_live_approval_allows_only_one_concurrent_approver(self):
        strategy = create_strategy(
            workspace=self.workspace,
            name="Momentum",
            created_by=self.owner,
        )
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [1]\n",
            parameters={"fast": 5},
            created_by=self.owner,
        )
        request_version_live_approval(version, actor=self.owner)

        def approve(actor, _extra):
            approve_version_live_approval(
                StrategyVersion.objects.get(pk=version.pk),
                actor=actor,
                confirm_review=True,
            )

        results = self._run_two(
            approve,
            (self.approver_a, None),
            (self.approver_b, None),
        )
        self.assertEqual(sum(1 for result in results if result == "ok"), 1, results)
        self.assertEqual(
            sum(1 for result in results if result.startswith("fail")), 1, results
        )

        from apps.strategies.models import StrategyVersionApproval

        approval = StrategyVersionApproval.objects.get(strategy_version=version)
        self.assertEqual(approval.status, "approved")
        self.assertIn(
            approval.approved_by_id,
            {self.approver_a.id, self.approver_b.id},
        )
