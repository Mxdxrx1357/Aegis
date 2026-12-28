"""Verify one real paper strategy link through the Compose worker and runner.

Run inside the production Compose backend service after the stack is healthy:

    docker compose -f docker-compose.prod.yml exec -T backend \\
      python manage.py verify_compose_paper_link

The command creates a temporary workspace, strategy, paper account and link.
It then ingests one new candle through ``ingest_candles``, which queues the
normal ``run_paper_strategy_links`` Celery task. The worker must call the
runner service, start the sandbox image and place a filled paper order. The
command polls for that order and removes the temporary workspace afterward.
"""

import time
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.ingestion import CandleRecord, ingest_candles
from apps.markets.models import Candle, Instrument
from apps.markets.provenance import AEGIS_SOURCE
from apps.paper_trading.models import PaperOrder, PaperStrategyLink
from apps.paper_trading.services import create_account, create_strategy_link
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Workspace
from apps.workspaces.services import create_workspace

VERIFY_SLUG = "compose-sandbox-verification"
VERIFY_EMAIL = "compose-verify@aegis.test"
STRATEGY_CODE = """\
def generate_signals(prices, parameters):
    signals = [0]
    for index in range(1, len(prices)):
        signals.append(1 if prices[index] > prices[index - 1] else 0)
    return signals
"""


class Command(BaseCommand):
    help = "Run one paper strategy link through the production worker and sandbox runner."

    def add_arguments(self, parser):
        parser.add_argument("--timeout", type=float, default=120.0)
        parser.add_argument("--keep", action="store_true", help="Keep the verification workspace.")

    def handle(self, *args, **options):
        timeout = options["timeout"]
        keep = options["keep"]
        if timeout <= 0:
            raise CommandError("--timeout must be greater than zero.")

        Workspace.objects.filter(slug=VERIFY_SLUG).delete()
        user = User.objects.filter(email=VERIFY_EMAIL).first()
        if user is None:
            user = User.objects.create_user(email=VERIFY_EMAIL)
        workspace = create_workspace(
            name="Compose sandbox verification",
            owner=user,
            slug=VERIFY_SLUG,
        )
        try:
            order = self._verify(workspace=workspace, user=user, timeout=timeout)
            fill = order.fills.first()
            order_values = {
                "id": order.id,
                "status": order.status,
                "side": order.side,
                "quantity": order.quantity,
                "fill_price": fill.price if fill is not None else None,
                "fill_fee": fill.fee if fill is not None else None,
            }
        finally:
            if not keep:
                Workspace.objects.filter(pk=workspace.pk).delete()
        self.stdout.write(self.style.SUCCESS("Compose paper strategy link verified."))
        self.stdout.write(f"Order id: {order_values['id']}")
        self.stdout.write(f"Order status: {order_values['status']}")
        self.stdout.write(f"Side: {order_values['side']}")
        self.stdout.write(f"Quantity: {order_values['quantity']}")
        if order_values["fill_price"] is not None:
            self.stdout.write(f"Fill price: {order_values['fill_price']}")
            self.stdout.write(f"Fill fee: {order_values['fill_fee']}")

    def _verify(self, *, workspace, user, timeout):
        strategy = create_strategy(
            workspace=workspace,
            name="Compose verification momentum",
            created_by=user,
        )
        version = add_strategy_version(
            strategy=strategy,
            code=STRATEGY_CODE,
            created_by=user,
        )
        instrument = Instrument.objects.create(
            market=Instrument.Market.CRYPTO,
            exchange="AEGIS",
            symbol="COMPOSEVERIFY",
            name="Compose verification pair",
            base_currency="BASE",
            quote_currency="USD",
        )
        start = timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=60)
        prices = [Decimal("100") + Decimal(index) for index in range(30)]
        prices += [Decimal("129") - Decimal(index) for index in range(1, 31)]
        Candle.objects.bulk_create(
            [
                Candle(
                    instrument=instrument,
                    timeframe="1h",
                    timestamp=start + timedelta(hours=index),
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal("10"),
                    source=AEGIS_SOURCE,
                )
                for index, price in enumerate(prices)
            ]
        )
        account = create_account(
            workspace=workspace,
            name="Compose verification account",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("5"),
            created_by=user,
        )
        link = create_strategy_link(
            account=account,
            strategy_version=version,
            instrument=instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=user,
        )
        new_timestamp = start + timedelta(hours=len(prices))
        ingest_candles(
            instrument=instrument,
            timeframe="1h",
            records=[
                CandleRecord(
                    timestamp=new_timestamp,
                    open=Decimal("101"),
                    high=Decimal("101"),
                    low=Decimal("101"),
                    close=Decimal("101"),
                    volume=Decimal("10"),
                )
            ],
            source=AEGIS_SOURCE,
        )

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            order = (
                PaperOrder.objects.filter(source_link=link)
                .prefetch_related("fills")
                .order_by("-created_at")
                .first()
            )
            if order is not None and order.status == PaperOrder.Status.FILLED:
                return order
            link.refresh_from_db(fields=["last_candle_at", "last_error", "last_signal"])
            if link.last_error:
                self.stderr.write(f"Link last error: {link.last_error}")
            time.sleep(2)

        link = PaperStrategyLink.objects.filter(pk=link.pk).first()
        detail = link.last_error if link is not None and link.last_error else "no filled order appeared"
        raise CommandError(
            f"Verification timed out after {timeout:g} seconds: {detail}."
        )
