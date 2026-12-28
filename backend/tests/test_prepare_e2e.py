from django.core.management import call_command
from django.test import TestCase

from apps.brokers.models import BrokerConnection, BrokerOrder
from apps.paper_trading.models import PaperAccount
from apps.workspaces.models import Workspace


class PrepareE2ETests(TestCase):
    def test_prepare_e2e_seeds_broker_and_paper_data_for_mobile_checks(self):
        call_command("prepare_e2e", verbosity=0)
        workspace = Workspace.objects.get(name="Demo Desk")
        connection = BrokerConnection.objects.get(workspace=workspace, name="Demo Broker")
        self.assertTrue(connection.is_active)
        self.assertEqual(connection.orders.count(), 2)
        self.assertEqual(
            connection.orders.filter(status=BrokerOrder.STATUS_FILLED).count(), 1
        )
        account = PaperAccount.objects.get(workspace=workspace, name="Paper Desk")
        self.assertGreaterEqual(account.orders.count(), 2)
