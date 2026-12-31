"""Prepare a clean database for browser end-to-end tests."""

from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounts.models import User
from apps.brokers.models import BrokerConnection
from apps.brokers.services import (
    create_broker_connection,
    place_broker_order,
    verify_broker_connection,
)
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperTradingControl
from apps.workspaces.management.commands.seed_demo import (
    DEMO_EMAIL,
    DEMO_PASSWORD,
    DEMO_WORKSPACE_NAME,
)
from apps.workspaces.models import Workspace, WorkspacePortfolioLimits


class Command(BaseCommand):
    help = "Remove old e2e users and seed the demo workspace for Playwright tests."

    def handle(self, *args, **options):
        # Workspaces point at their creator with a protected foreign key, so
        # remove e2e-owned workspaces before removing the e2e users.
        Workspace.objects.filter(created_by__email__startswith="e2e-").delete()
        deleted, _ = User.objects.filter(email__startswith="e2e-").delete()
        demo_workspace = Workspace.objects.filter(
            created_by__email=DEMO_EMAIL, name=DEMO_WORKSPACE_NAME
        ).first()
        if demo_workspace is not None:
            # Old runs can leave cloned accounts, positions and risk limits
            # behind. Clear them so the seed starts from the same state as CI.
            PaperAccount.objects.filter(workspace=demo_workspace).delete()
            BrokerConnection.objects.filter(workspace=demo_workspace).delete()
            WorkspacePortfolioLimits.objects.filter(workspace=demo_workspace).update(
                max_gross_exposure=None,
                max_net_exposure=None,
                max_instrument_exposure=None,
                max_account_exposure=None,
                max_link_exposure=None,
                max_daily_loss=None,
            )
            PaperTradingControl.objects.filter(workspace=demo_workspace).update(
                auto_trading_paused=False, paused_at=None
            )
        call_command("seed_demo", "--synthetic", stdout=self.stdout)
        demo = User.objects.filter(email=DEMO_EMAIL).first()
        if demo is not None:
            # Keep the demo login and 2FA state predictable between test runs.
            demo.set_password(DEMO_PASSWORD)
            demo.two_factor_enabled = False
            demo.two_factor_secret = ""
            demo.two_factor_recovery_codes = []
            demo.save(
                update_fields=[
                    "password",
                    "two_factor_enabled",
                    "two_factor_secret",
                    "two_factor_recovery_codes",
                    "updated_at",
                ]
            )
        seeded_broker = self._seed_broker(demo)
        self.stdout.write(
            self.style.SUCCESS(
                f"E2E environment ready (removed {deleted} rows)."
                + (" Simulated broker seeded." if seeded_broker else "")
            )
        )

    def _seed_broker(self, user) -> bool:
        """Create one simulated broker connection with orders for mobile checks."""
        if user is None:
            return False
        workspace = Workspace.objects.filter(
            created_by=user, name=DEMO_WORKSPACE_NAME
        ).first()
        if workspace is None:
            return False
        instrument = Instrument.objects.filter(symbol="BTCUSDT").first()
        price = (
            Candle.objects.filter(instrument=instrument)
            .order_by("-timestamp")
            .values_list("close", flat=True)
            .first()
            if instrument is not None
            else None
        )
        if instrument is None or price is None:
            return False
        price = Decimal(str(price))
        connection = create_broker_connection(
            workspace=workspace,
            name="Demo Broker",
            provider=BrokerConnection.PROVIDER_SIMULATED,
            mode=BrokerConnection.MODE_PAPER,
            credentials={"starting_cash": "100000"},
            actor=user,
        )
        verify_broker_connection(connection, actor=user)
        quantity = max(
            (Decimal("2500") / price).quantize(Decimal("0.001")), Decimal("0.001")
        )
        place_broker_order(
            connection=connection,
            symbol="BTCUSDT",
            side="buy",
            order_type="market",
            quantity=quantity,
            instrument=instrument,
            actor=user,
        )
        place_broker_order(
            connection=connection,
            symbol="BTCUSDT",
            side="buy",
            order_type="limit",
            quantity=quantity,
            limit_price=(price * Decimal("0.5")).quantize(Decimal("0.01")),
            instrument=instrument,
            actor=user,
        )
        return True
