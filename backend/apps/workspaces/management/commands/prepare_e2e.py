"""Prepare a clean database for browser end-to-end tests."""

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounts.models import User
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
        call_command("seed_demo")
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
        self.stdout.write(self.style.SUCCESS(f"E2E environment ready (removed {deleted} rows)."))
