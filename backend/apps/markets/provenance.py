"""Source labels for candles that predate provenance tracking.

Candles written before migration ``markets.0005`` have an empty ``source``. The
instrument exchange is the only hint left. Only exchanges that map to one
known writer are labeled; every other exchange stays blank so replay never
claims a provider that may not have written the row.
"""

# Exchange (upper case) to source label for rows that were stored before
# provenance existed. KRAKEN and STOOQ are kept so databases that synced those
# providers before 0005 are covered too.
EXCHANGE_SOURCES = {
    "BINANCE": "binance",
    "KRAKEN": "kraken",
    "STOOQ": "stooq",
    "AEGIS": "aegis",
}

# Source written by ``seed_demo`` for generated demo bars. They imitate a
# Binance instrument but are not real Binance data, so they get their own label.
SEED_SOURCE = "seed"

# Source for synthetic rows Aegis creates itself, such as the Compose
# verification pair on the AEGIS exchange.
AEGIS_SOURCE = "aegis"


def source_for_exchange(exchange: str | None) -> str:
    """Return the legacy source label for ``exchange``, or ``""`` if unknown."""
    return EXCHANGE_SOURCES.get((exchange or "").strip().upper(), "")
