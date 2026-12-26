from django.test import TestCase

from apps.brokers.adapters import CoinbaseBrokerAdapter, get_adapter
from apps.brokers.models import BrokerConnection
from apps.brokers.services import encrypt_credentials
from apps.accounts.models import User
from apps.workspaces.services import create_workspace


class CoinbaseAdapterTests(TestCase):
    def test_provider_uses_coinbase_paper_adapter(self):
        owner = User.objects.create_user(email="owner@example.com")
        workspace = create_workspace(name="Desk", owner=owner)
        connection = BrokerConnection.objects.create(
            workspace=workspace,
            name="Coinbase paper",
            provider=BrokerConnection.PROVIDER_COINBASE,
            mode=BrokerConnection.MODE_PAPER,
            encrypted_credentials=encrypt_credentials({"starting_cash": "5000"}),
        )
        adapter = get_adapter(connection)
        self.assertIsInstance(adapter, CoinbaseBrokerAdapter)
        self.assertEqual(adapter.starting_cash, 5000)
        self.assertEqual(adapter.verify()["ok"], True)
