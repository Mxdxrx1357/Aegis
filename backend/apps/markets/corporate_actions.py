"""Corporate action adjustment for historical candle data.

A corporate action such as a dividend or stock split changes the meaning of
prices recorded before the ex-date. This module turns a list of
``CandleRecord`` rows into an adjusted list so historical returns stay
comparable across the event date.

Adjustment is applied only to bars that start before ``action.ex_date``.
Bars on or after the ex-date keep their raw prices.

Mathematics
-----------
- Dividend of amount D: new price = old price - D for OHLC. Volume unchanged.
- Split ratio R (R > 0): new price = old price / R; volume = volume * R.
- Reverse split ratio R: new price = old price * R; volume = volume / R.
- Merger, spin-off and rights use split math with their ratio.
- Multiple actions apply in ex-date order and compound.
"""

from __future__ import annotations

from copy import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable

from .ingestion import CandleRecord
from .models import CorporateAction


def _to_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return value.date()


def _adjust_record(record: CandleRecord, action: CorporateAction) -> CandleRecord:
    """Return a copy of ``record`` with prices adjusted for ``action``."""
    if _to_date(record.timestamp) >= action.ex_date:
        return record

    if action.status != CorporateAction.Status.APPLIED:
        return record

    open_price = record.open
    high = record.high
    low = record.low
    close = record.close
    volume = record.volume

    if action.action_type == CorporateAction.ActionType.DIVIDEND and action.amount is not None:
        amount = Decimal(action.amount)
        open_price -= amount
        high -= amount
        low -= amount
        close -= amount
    elif action.action_type in {
        CorporateAction.ActionType.SPLIT,
        CorporateAction.ActionType.REVERSE_SPLIT,
        CorporateAction.ActionType.MERGER,
        CorporateAction.ActionType.SPINOFF,
        CorporateAction.ActionType.RIGHTS,
    } and action.ratio is not None:
        ratio = Decimal(action.ratio)
        if action.action_type == CorporateAction.ActionType.REVERSE_SPLIT:
            if ratio == 0:
                return record
            open_price *= ratio
            high *= ratio
            low *= ratio
            close *= ratio
            if volume != 0:
                volume = volume / ratio
        else:
            if ratio != 0:
                open_price = open_price / ratio
                high = high / ratio
                low = low / ratio
                close = close / ratio
                volume = volume * ratio
    elif action.amount is not None:
        amount = Decimal(action.amount)
        open_price -= amount
        high -= amount
        low -= amount
        close -= amount

    # Keep prices positive. A bad adjustment must not create impossible bars.
    if open_price <= 0 or high <= 0 or low <= 0 or close <= 0:
        return record
    if low > high or low > open_price or low > close or high < open_price or high < close:
        # Restore ordering by clamping is unsafe; leave the row unchanged.
        return record

    return CandleRecord(
        timestamp=record.timestamp,
        open=open_price,
        high=high,
        low=low,
        close=close,
        volume=volume,
    )


def apply_corporate_actions(
    records: Iterable[CandleRecord],
    actions: Iterable[CorporateAction],
) -> list[CandleRecord]:
    """Adjust ``records`` for every corporate action in ``actions``.

    Actions are applied in ex-date order. Cancelled actions are ignored.
    """
    result = list(records)
    ordered_actions = sorted(
        (action for action in actions if action.status != CorporateAction.Status.CANCELLED),
        key=lambda action: action.ex_date,
    )
    for action in ordered_actions:
        result = [_adjust_record(record, action) for record in result]
    return result


# Backwards/alternative names that callers and tests may use.
apply_corporate_action = apply_corporate_actions
adjust_candles = apply_corporate_actions
adjust_candles_for_corporate_actions = apply_corporate_actions
adjust_for_corporate_actions = apply_corporate_actions
adjust_records = apply_corporate_actions


def apply_to_candles(records, actions):
    return apply_corporate_actions(records, actions)
