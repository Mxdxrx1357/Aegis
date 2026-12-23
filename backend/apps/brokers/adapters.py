"""Broker adapters for simulated and Alpaca accounts."""

import json
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from django.conf import settings

from apps.markets.models import Candle, Instrument

from .crypto import decrypt_credentials


class BrokerError(Exception):
    """A broker rejected a request or could not be reached."""


def _decimal(value, default=Decimal("0")) -> Decimal:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01")), "f")


def _quantity(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _latest_price(symbol: str) -> Decimal | None:
    instrument = (
        Instrument.objects.filter(symbol__iexact=symbol).order_by("symbol").first()
    )
    if instrument is None:
        return None
    close = (
        Candle.objects.filter(instrument=instrument)
        .order_by("-timestamp")
        .values_list("close", flat=True)
        .first()
    )
    return close


class SimulatedBrokerAdapter:
    """A local broker that fills market orders at the latest stored candle."""

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.starting_cash = _decimal(credentials.get("starting_cash"), Decimal("100000"))

    def verify(self) -> dict:
        return {
            "ok": True,
            "message": f"Simulated account ready with {_money(self.starting_cash)} USD.",
        }

    def _filled_orders(self):
        return self.connection.orders.filter(status="filled").order_by("created_at", "id")

    def cash(self) -> Decimal:
        cash = self.starting_cash
        for order in self._filled_orders():
            notional = order.filled_quantity * (order.filled_price or Decimal("0"))
            cash += notional if order.side == "sell" else -notional
        return cash

    def list_positions(self) -> list[dict]:
        totals: dict[str, list] = {}
        for order in self._filled_orders():
            row = totals.setdefault(order.symbol, [Decimal("0"), Decimal("0"), Decimal("0")])
            sign = Decimal("-1") if order.side == "sell" else Decimal("1")
            row[0] += sign * order.filled_quantity
            row[1] += order.filled_quantity * (order.filled_price or Decimal("0"))
            row[2] += order.filled_quantity
        positions = []
        for symbol, (quantity, cost, bought_quantity) in totals.items():
            if quantity == 0:
                continue
            avg_price = cost / bought_quantity if bought_quantity else Decimal("0")
            market_price = _latest_price(symbol) or avg_price
            market_value = quantity * market_price
            unrealized = (market_price - avg_price) * quantity
            positions.append(
                {
                    "symbol": symbol,
                    "qty": _quantity(quantity),
                    "avg_entry_price": _money(avg_price),
                    "market_value": _money(market_value),
                    "unrealized_pl": _money(unrealized),
                }
            )
        return positions

    def get_account(self) -> dict:
        cash = self.cash()
        positions = self.list_positions()
        positions_value = sum(
            (Decimal(item["market_value"]) for item in positions), Decimal("0")
        )
        equity = cash + positions_value
        return {
            "id": str(self.connection.id),
            "cash": _money(cash),
            "equity": _money(equity),
            "buying_power": _money(cash),
            "currency": "USD",
            "status": "ACTIVE",
            "mode": self.connection.mode,
        }

    def submit_order(self, order) -> dict:
        broker_id = f"sim-{order.id.hex[:12]}"
        if order.order_type == "market":
            price = _latest_price(order.symbol)
            if price is None:
                raise BrokerError(f"No stored market price for {order.symbol}.")
            return {
                "broker_order_id": broker_id,
                "status": "filled",
                "filled_quantity": order.quantity,
                "filled_price": price,
            }
        price = _latest_price(order.symbol)
        if price is None:
            raise BrokerError(f"No stored market price for {order.symbol}.")
        marketable = (
            order.side == "buy" and order.limit_price >= price
        ) or (order.side == "sell" and order.limit_price <= price)
        if marketable:
            return {
                "broker_order_id": broker_id,
                "status": "filled",
                "filled_quantity": order.quantity,
                "filled_price": price,
            }
        return {
            "broker_order_id": broker_id,
            "status": "submitted",
            "filled_quantity": Decimal("0"),
            "filled_price": None,
        }

    def cancel_order(self, broker_order_id: str) -> dict:
        return {"broker_order_id": broker_order_id, "status": "canceled"}


class AlpacaBrokerAdapter:
    """Alpaca REST adapter. Paper and live accounts use different base URLs."""

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.api_key = credentials.get("api_key", "")
        self.api_secret = credentials.get("api_secret", "")
        default_base = (
            "https://paper-api.alpaca.markets"
            if connection.mode == "paper"
            else "https://api.alpaca.markets"
        )
        self.base_url = (
            connection.base_url or credentials.get("base_url") or default_base
        ).rstrip("/")

    def _request(self, method: str, path: str, payload=None) -> dict | list:
        if not self.api_key or not self.api_secret:
            raise BrokerError("Alpaca API key and secret are required.")
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={
                "APCA-API-KEY-ID": self.api_key,
                "APCA-API-SECRET-KEY": self.api_secret,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        timeout = getattr(settings, "BROKER_HTTP_TIMEOUT_SECONDS", 10)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = json.loads(exc.read().decode("utf-8"))
                detail = body.get("message") or body.get("error") or ""
            except (ValueError, UnicodeDecodeError):
                detail = ""
            raise BrokerError(
                f"Alpaca returned {exc.code}." + (f" {detail}" if detail else "")
            ) from exc
        except urllib.error.URLError as exc:
            raise BrokerError(f"Cannot reach Alpaca: {exc.reason}") from exc

    def verify(self) -> dict:
        account = self._request("GET", "/v2/account")
        return {
            "ok": True,
            "message": f"Connected to Alpaca account ({account.get('status', 'active')}).",
        }

    def get_account(self) -> dict:
        account = self._request("GET", "/v2/account")
        return {
            "id": account.get("id", ""),
            "cash": account.get("cash", "0"),
            "equity": account.get("equity", "0"),
            "buying_power": account.get("buying_power", "0"),
            "currency": account.get("currency", "USD"),
            "status": account.get("status", ""),
            "mode": self.connection.mode,
        }

    def list_positions(self) -> list[dict]:
        rows = self._request("GET", "/v2/positions")
        return [
            {
                "symbol": row.get("symbol", ""),
                "qty": row.get("qty", "0"),
                "avg_entry_price": row.get("avg_entry_price", "0"),
                "market_value": row.get("market_value", "0"),
                "unrealized_pl": row.get("unrealized_pl", "0"),
            }
            for row in rows
        ]

    def submit_order(self, order) -> dict:
        payload = {
            "symbol": order.symbol,
            "qty": _quantity(order.quantity),
            "side": order.side,
            "type": order.order_type,
            "time_in_force": "day",
        }
        if order.order_type == "limit":
            payload["limit_price"] = format(order.limit_price, "f")
        raw = self._request("POST", "/v2/orders", payload)
        status = raw.get("status", "new")
        if status == "filled":
            mapped = "filled"
        elif status in {"canceled", "expired", "pending_cancel"}:
            mapped = "canceled"
        elif status in {"rejected", "done_for_day"}:
            mapped = "rejected"
        else:
            mapped = "submitted"
        return {
            "broker_order_id": str(raw.get("id", "")),
            "status": mapped,
            "filled_quantity": _decimal(raw.get("filled_qty")),
            "filled_price": (
                _decimal(raw.get("filled_avg_price"))
                if raw.get("filled_avg_price")
                else None
            ),
        }

    def cancel_order(self, broker_order_id: str) -> dict:
        self._request("DELETE", f"/v2/orders/{broker_order_id}")
        return {"broker_order_id": broker_order_id, "status": "canceled"}


def get_adapter(connection):
    credentials = decrypt_credentials(connection.encrypted_credentials)
    if connection.provider == "simulated":
        return SimulatedBrokerAdapter(connection, credentials)
    if connection.provider == "alpaca":
        return AlpacaBrokerAdapter(connection, credentials)
    raise BrokerError(f"Unsupported broker provider: {connection.provider}.")
