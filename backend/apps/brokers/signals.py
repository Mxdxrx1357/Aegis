"""Signal receivers for automatic broker strategy links."""

import logging

from django.dispatch import receiver

from apps.markets.ingestion import candles_ingested

logger = logging.getLogger(__name__)


@receiver(candles_ingested)
def dispatch_broker_strategy_links(
    sender, instrument_id, timeframe, timestamps, **kwargs
):
    """Queue broker strategy links for new candles after ingestion commits."""
    from .tasks import run_broker_strategy_links

    try:
        run_broker_strategy_links.delay(
            str(instrument_id),
            timeframe,
            [timestamp.isoformat() for timestamp in timestamps],
        )
    except Exception:  # noqa: BLE001 - a broker outage must not fail ingestion.
        logger.exception(
            "Could not queue broker strategy links for %s %s", instrument_id, timeframe
        )
