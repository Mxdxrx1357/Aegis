"""Broker adapters for simulated, Alpaca, Binance, IBKR and MT5 bridge accounts."""

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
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

    broker_prefix = "sim"
    default_cash = Decimal("100000")
    provider_label = "Simulated"

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.starting_cash = _decimal(credentials.get("starting_cash"), self.default_cash)

    def verify(self) -> dict:
        return {
            "ok": True,
            "message": f"{self.provider_label} account ready with {_money(self.starting_cash)} USD.",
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

    def _order_price(self, order) -> Decimal | None:
        if order.instrument_id:
            close = (
                Candle.objects.filter(instrument_id=order.instrument_id)
                .order_by("-timestamp", "-id")
                .values_list("close", flat=True)
                .first()
            )
            if close is not None:
                return Decimal(close)
        return _latest_price(order.broker_symbol or order.symbol) or _latest_price(
            order.symbol
        )

    def submit_order(self, order) -> dict:
        broker_id = f"{self.broker_prefix}-{order.id.hex[:12]}"
        if order.order_type == "market":
            price = self._order_price(order)
            if price is None:
                raise BrokerError(f"No stored market price for {order.symbol}.")
            return {
                "broker_order_id": broker_id,
                "status": "filled",
                "filled_quantity": order.quantity,
                "filled_price": price,
            }
        price = self._order_price(order)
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

    def cancel_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        return {"broker_order_id": broker_order_id, "status": "canceled"}

    def get_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        order = self.connection.orders.filter(broker_order_id=broker_order_id).first()
        if order is None:
            raise BrokerError("Simulated order was not found.")
        status = order.status
        filled_quantity = order.filled_quantity
        filled_price = order.filled_price
        if status == "submitted" and order.order_type == "limit":
            price = self._order_price(order)
            marketable = price is not None and (
                (order.side == "buy" and order.limit_price >= price)
                or (order.side == "sell" and order.limit_price <= price)
            )
            if marketable:
                status = "filled"
                filled_quantity = order.quantity
                filled_price = price
        return {
            "broker_order_id": broker_order_id,
            "status": status,
            "filled_quantity": filled_quantity,
            "filled_price": filled_price,
        }


class CoinbaseBrokerAdapter(SimulatedBrokerAdapter):
    """A local Coinbase-style paper broker using stored market prices."""

    broker_prefix = "cb"
    default_cash = Decimal("25000")
    provider_label = "Coinbase paper"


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
            "symbol": order.broker_symbol or order.symbol,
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

    def cancel_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        self._request("DELETE", f"/v2/orders/{broker_order_id}")
        return {"broker_order_id": broker_order_id, "status": "canceled"}

    def get_latest_price(self, symbol: str) -> Decimal | None:
        """Return the latest trade price, preferring the real-time cache."""
        try:
            from apps.markets.realtime_alpaca import get_cached_price

            cached = get_cached_price(symbol)
            if cached is not None:
                return cached
        except Exception:  # noqa: BLE001
            pass
        try:
            raw = self._data_request("GET", f"/v2/stocks/{symbol}/trades/latest")
        except BrokerError:
            return None
        trade = raw.get("trade") if isinstance(raw, dict) else None
        price = (trade or {}).get("p") if isinstance(trade, dict) else None
        return _decimal(price)

    def _data_request(self, method: str, path: str, payload=None) -> dict | list:
        if not self.api_key or not self.api_secret:
            raise BrokerError("Alpaca API key and secret are required.")
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"https://data.alpaca.markets{path}",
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
        except (urllib.error.HTTPError, urllib.error.URLError):
            raise BrokerError("Alpaca market data unavailable.")

    def get_order_by_client_order_id(self, client_order_id: str, symbol: str | None = None) -> dict | None:
        if not client_order_id:
            return None
        try:
            raw = self._request("GET", f"/v2/orders:by_client_order_id/{client_order_id}")
        except BrokerError:
            return None
        if not isinstance(raw, dict):
            return None
        return self._map_alpaca_order(raw)

    def get_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        raw = self._request("GET", f"/v2/orders/{broker_order_id}")
        return self._map_alpaca_order(raw, default_id=broker_order_id)

    @staticmethod
    def _map_alpaca_order(raw: dict, default_id: str = "") -> dict:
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
            "broker_order_id": str(raw.get("id", default_id)),
            "status": mapped,
            "filled_quantity": _decimal(raw.get("filled_qty")),
            "filled_price": (
                _decimal(raw.get("filled_avg_price"))
                if raw.get("filled_avg_price")
                else None
            ),
        }


class BinanceBrokerAdapter:
    """Binance Spot REST adapter with HMAC-SHA256 signed requests."""

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.api_key = credentials.get("api_key", "")
        self.api_secret = credentials.get("api_secret", "")
        self.base_url = (
            connection.base_url or credentials.get("base_url") or "https://api.binance.com"
        ).rstrip("/")

    def _request(self, method: str, path: str, params: dict | None = None) -> dict | list:
        if not self.api_key or not self.api_secret:
            raise BrokerError("Binance API key and secret are required.")
        payload = dict(params or {})
        payload["timestamp"] = int(time.time() * 1000)
        payload["recvWindow"] = 5000
        query = urllib.parse.urlencode(payload)
        signature = hmac.new(
            self.api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        url = f"{self.base_url}{path}?{query}&signature={signature}"
        request = urllib.request.Request(
            url,
            method=method,
            headers={
                "X-MBX-APIKEY": self.api_key,
                "Accept": "application/json",
            },
        )
        timeout = getattr(settings, "BROKER_HTTP_TIMEOUT_SECONDS", 10)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 451:
                raise BrokerError(
                    "Binance returned 451: Binance is not available from this "
                    "server's location."
                ) from exc
            detail = ""
            try:
                body = json.loads(exc.read().decode("utf-8"))
                detail = body.get("msg") or ""
            except (ValueError, UnicodeDecodeError):
                detail = ""
            raise BrokerError(
                f"Binance returned {exc.code}." + (f" {detail}" if detail else "")
            ) from exc
        except urllib.error.URLError as exc:
            raise BrokerError(f"Cannot reach Binance: {exc.reason}") from exc

    def verify(self) -> dict:
        self._request("GET", "/api/v3/account")
        return {"ok": True, "message": "Connected to Binance Spot account."}

    def get_account(self) -> dict:
        account = self._request("GET", "/api/v3/account")
        balances = account.get("balances", []) if isinstance(account, dict) else []
        quote = "USDT"
        cash = Decimal("0")
        for row in balances:
            if row.get("asset") == quote:
                cash = _decimal(row.get("free")) + _decimal(row.get("locked"))
                break
        return {
            "id": str(account.get("accountType", "spot")) if isinstance(account, dict) else "spot",
            "cash": _money(cash),
            "equity": _money(cash),
            "buying_power": _money(cash),
            "currency": quote,
            "status": "ACTIVE",
            "mode": self.connection.mode,
        }

    def list_positions(self) -> list[dict]:
        account = self._request("GET", "/api/v3/account")
        balances = account.get("balances", []) if isinstance(account, dict) else []
        positions = []
        for row in balances:
            asset = str(row.get("asset", ""))
            total = _decimal(row.get("free")) + _decimal(row.get("locked"))
            if not asset or asset == "USDT" or total <= 0:
                continue
            positions.append(
                {
                    "symbol": asset,
                    "qty": _quantity(total),
                    "avg_entry_price": "0",
                    "market_value": "0",
                    "unrealized_pl": "0",
                }
            )
        return positions

    def submit_order(self, order) -> dict:
        params = {
            "symbol": order.broker_symbol or order.symbol,
            "side": order.side.upper(),
            "type": order.order_type.upper(),
            "quantity": _quantity(order.quantity),
            "newOrderRespType": "FULL",
        }
        if getattr(order, "client_order_id", None):
            params["newClientOrderId"] = order.client_order_id
        if order.order_type == "limit":
            params["price"] = format(order.limit_price, "f")
            params["timeInForce"] = "GTC"
        raw = self._request("POST", "/api/v3/order", params)
        status = str(raw.get("status", "NEW"))
        if status == "FILLED":
            mapped = "filled"
        elif status in {"CANCELED", "EXPIRED"}:
            mapped = "canceled"
        elif status == "REJECTED":
            mapped = "rejected"
        else:
            mapped = "submitted"
        fills = raw.get("fills") or []
        filled_qty = sum((_decimal(fill.get("qty")) for fill in fills), Decimal("0"))
        filled_price = _decimal(raw.get("price")) if raw.get("price") else None
        return {
            "broker_order_id": str(raw.get("orderId", "")),
            "status": mapped,
            "filled_quantity": filled_qty or _decimal(raw.get("executedQty")),
            "filled_price": filled_price,
        }

    def cancel_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        if not symbol:
            raise BrokerError("Binance needs the symbol to cancel an order.")
        self._request(
            "DELETE", "/api/v3/order", {"symbol": symbol, "orderId": broker_order_id}
        )
        return {"broker_order_id": broker_order_id, "status": "canceled"}

    def get_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        if not symbol:
            raise BrokerError("Binance needs the symbol to check an order.")
        raw = self._request(
            "GET", "/api/v3/order", {"symbol": symbol, "orderId": broker_order_id}
        )
        status = str(raw.get("status", "NEW"))
        if status == "FILLED":
            mapped = "filled"
        elif status in {"CANCELED", "EXPIRED"}:
            mapped = "canceled"
        elif status == "REJECTED":
            mapped = "rejected"
        else:
            mapped = "submitted"
        executed = _decimal(raw.get("executedQty"))
        quote = _decimal(raw.get("cummulativeQuoteQty"))
        average = (quote / executed) if executed > 0 and quote > 0 else None
        return {
            "broker_order_id": str(raw.get("orderId", broker_order_id)),
            "status": mapped,
            "filled_quantity": executed,
            "filled_price": average or (_decimal(raw.get("price")) if raw.get("price") else None),
        }

    def get_order_by_client_order_id(self, client_order_id: str, symbol: str | None = None) -> dict | None:
        if not client_order_id or not symbol:
            return None
        try:
            raw = self._request(
                "GET", "/api/v3/order", {"symbol": symbol, "origClientOrderId": client_order_id}
            )
        except BrokerError:
            return None
        if not isinstance(raw, dict):
            return None
        status = str(raw.get("status", "NEW"))
        if status == "FILLED":
            mapped = "filled"
        elif status in {"CANCELED", "EXPIRED"}:
            mapped = "canceled"
        elif status == "REJECTED":
            mapped = "rejected"
        else:
            mapped = "submitted"
        executed = _decimal(raw.get("executedQty"))
        quote = _decimal(raw.get("cummulativeQuoteQty"))
        average = (quote / executed) if executed > 0 and quote > 0 else None
        return {
            "broker_order_id": str(raw.get("orderId", "")),
            "status": mapped,
            "filled_quantity": executed,
            "filled_price": average or (_decimal(raw.get("price")) if raw.get("price") else None),
        }




class InteractiveBrokersAdapter:
    """Interactive Brokers Client Portal Web API adapter.

    Set ``base_url`` to the Client Portal gateway URL, for example
    ``https://localhost:5000/v1/api``. Credentials need ``account_id`` and an
    optional ``token`` bearer value.
    """

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.account_id = str(credentials.get("account_id", "")).strip()
        self.token = credentials.get("token", "")
        self.base_url = (
            connection.base_url or credentials.get("base_url") or "https://localhost:5000/v1/api"
        ).rstrip("/")

    def _request(self, method: str, path: str, payload=None) -> dict | list:
        if not self.account_id:
            raise BrokerError("Interactive Brokers account id is required.")
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, method=method, headers=headers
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
                detail = body.get("error") or body.get("message") or ""
            except (ValueError, UnicodeDecodeError):
                detail = ""
            raise BrokerError(
                f"Interactive Brokers returned {exc.code}." + (f" {detail}" if detail else "")
            ) from exc
        except urllib.error.URLError as exc:
            raise BrokerError(f"Cannot reach Interactive Brokers: {exc.reason}") from exc

    def verify(self) -> dict:
        status = self._request("GET", "/iserver/auth/status")
        if isinstance(status, dict) and status.get("authenticated") is False:
            raise BrokerError("Interactive Brokers gateway is not authenticated.")
        return {"ok": True, "message": "Connected to Interactive Brokers gateway."}

    def get_account(self) -> dict:
        ledger = self._request("GET", f"/portfolio/{self.account_id}/ledger")
        if not isinstance(ledger, dict):
            ledger = {}
        base = ledger.get("BASE") or ledger.get(self.account_id) or ledger
        if not isinstance(base, dict):
            base = {}
        cash = _decimal(base.get("cashbalance") or base.get("cash"))
        equity = _decimal(base.get("netliquidatingvalue") or base.get("equity"))
        buying_power = _decimal(base.get("buyingpower") or base.get("availablefunds"))
        return {
            "id": self.account_id,
            "cash": _money(cash),
            "equity": _money(equity or cash),
            "buying_power": _money(buying_power or cash),
            "currency": str(base.get("currency", "USD")),
            "status": "ACTIVE",
            "mode": self.connection.mode,
        }

    def list_positions(self) -> list[dict]:
        rows = self._request("GET", f"/portfolio/{self.account_id}/positions/0")
        if not isinstance(rows, list):
            return []
        positions = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            positions.append(
                {
                    "symbol": str(row.get("contractDesc") or row.get("ticker") or ""),
                    "qty": str(row.get("position") or "0"),
                    "avg_entry_price": str(row.get("avgPrice") or "0"),
                    "market_value": str(row.get("mktValue") or "0"),
                    "unrealized_pl": str(row.get("unrealizedPnl") or "0"),
                }
            )
        return positions

    def submit_order(self, order) -> dict:
        payload = {
            "orders": [
                {
                    "conid": order.broker_symbol or order.symbol,
                    "side": "BUY" if order.side == "buy" else "SELL",
                    "orderType": "MKT" if order.order_type == "market" else "LMT",
                    "quantity": float(order.quantity),
                    "tif": "DAY",
                    **({"price": float(order.limit_price)} if order.limit_price else {}),
                    "isCcyConv": False,
                }
            ]
        }
        raw = self._request(
            "POST", f"/iserver/account/{self.account_id}/orders", payload
        )
        first = raw[0] if isinstance(raw, list) and raw else (raw if isinstance(raw, dict) else {})
        if isinstance(first, dict) and first.get("error"):
            raise BrokerError(str(first.get("error")))
        broker_id = str(
            first.get("order_id") or first.get("orderId") or first.get("id") or ""
        )
        return {
            "broker_order_id": broker_id,
            "status": "submitted",
            "filled_quantity": Decimal("0"),
            "filled_price": None,
        }

    def cancel_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        self._request(
            "DELETE", f"/iserver/account/{self.account_id}/order/{broker_order_id}"
        )
        return {"broker_order_id": broker_order_id, "status": "canceled"}

    def get_order_by_client_order_id(self, client_order_id: str, symbol: str | None = None) -> dict | None:
        if not client_order_id:
            return None
        try:
            raw = self._request("GET", f"/iserver/account/{self.account_id}/orders")
        except BrokerError:
            return None
        orders = raw.get("orders") if isinstance(raw, dict) else raw
        if not isinstance(orders, list):
            return None
        for row in orders:
            if not isinstance(row, dict):
                continue
            if str(row.get("clientOrderId") or row.get("client_order_id") or "") != str(client_order_id):
                continue
            order_id = row.get("orderId") or row.get("order_id")
            if order_id:
                return self.get_order(str(order_id), symbol)
        return None

    def get_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        raw = self._request(
            "GET", f"/iserver/account/order/status/{broker_order_id}"
        )
        if not isinstance(raw, dict):
            raw = {}
        raw_status = str(raw.get("order_status") or raw.get("status") or "").lower()
        if "filled" in raw_status:
            mapped = "filled"
        elif "cancel" in raw_status:
            mapped = "canceled"
        elif "reject" in raw_status or "inactive" in raw_status:
            mapped = "rejected"
        else:
            mapped = "submitted"
        filled_price = raw.get("averagePrice") or raw.get("avgPrice") or raw.get("price")
        return {
            "broker_order_id": broker_order_id,
            "status": mapped,
            "filled_quantity": _decimal(
                raw.get("filledQuantity") or raw.get("filled_quantity") or raw.get("filled_qty")
            ),
            "filled_price": _decimal(filled_price) if filled_price is not None else None,
        }


class MT5BridgeAdapter:
    """Generic HTTP bridge for a MetaTrader 5 terminal or gateway.

    The bridge must expose: ``GET /account``, ``GET /positions``,
    ``POST /orders``, ``GET /orders/{id}?symbol=...`` and
    ``DELETE /orders/{id}?symbol=...``. Each returns JSON with the same field
    names as the other broker adapters.
    """

    def __init__(self, connection, credentials: dict):
        self.connection = connection
        self.token = credentials.get("token", "")
        self.base_url = (connection.base_url or credentials.get("base_url") or "").rstrip("/")
        if not self.base_url:
            raise BrokerError("MT5 bridge base URL is required.")

    def _request(self, method: str, path: str, payload=None) -> dict | list:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, method=method, headers=headers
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
                detail = body.get("error") or body.get("message") or ""
            except (ValueError, UnicodeDecodeError):
                detail = ""
            raise BrokerError(
                f"MT5 bridge returned {exc.code}." + (f" {detail}" if detail else "")
            ) from exc
        except urllib.error.URLError as exc:
            raise BrokerError(f"Cannot reach MT5 bridge: {exc.reason}") from exc

    def verify(self) -> dict:
        self._request("GET", "/account")
        return {"ok": True, "message": "Connected to MT5 bridge."}

    def get_account(self) -> dict:
        account = self._request("GET", "/account")
        if not isinstance(account, dict):
            account = {}
        return {
            "id": str(account.get("id") or account.get("login") or "mt5"),
            "cash": str(account.get("cash") or account.get("balance") or "0"),
            "equity": str(account.get("equity") or account.get("balance") or "0"),
            "buying_power": str(account.get("buying_power") or account.get("margin_free") or "0"),
            "currency": str(account.get("currency") or "USD"),
            "status": str(account.get("status") or "ACTIVE"),
            "mode": self.connection.mode,
        }

    def list_positions(self) -> list[dict]:
        rows = self._request("GET", "/positions")
        if not isinstance(rows, list):
            return []
        positions = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            positions.append(
                {
                    "symbol": str(row.get("symbol", "")),
                    "qty": str(row.get("qty") or row.get("volume") or "0"),
                    "avg_entry_price": str(row.get("avg_entry_price") or row.get("price_open") or "0"),
                    "market_value": str(row.get("market_value") or "0"),
                    "unrealized_pl": str(row.get("unrealized_pl") or "0"),
                }
            )
        return positions

    def submit_order(self, order) -> dict:
        payload = {
            "symbol": order.broker_symbol or order.symbol,
            "side": order.side,
            "order_type": order.order_type,
            "quantity": _quantity(order.quantity),
            **(
                {"limit_price": format(order.limit_price, "f")}
                if order.limit_price is not None
                else {}
            ),
        }
        raw = self._request("POST", "/orders", payload)
        if not isinstance(raw, dict):
            raw = {}
        status = str(raw.get("status", "submitted"))
        if status not in {"filled", "canceled", "rejected", "submitted", "pending"}:
            status = "submitted"
        return {
            "broker_order_id": str(raw.get("broker_order_id") or raw.get("id") or ""),
            "status": status,
            "filled_quantity": _decimal(raw.get("filled_quantity")),
            "filled_price": _decimal(raw.get("filled_price")) if raw.get("filled_price") else None,
        }

    def cancel_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        query = f"?symbol={urllib.parse.quote(symbol)}" if symbol else ""
        self._request("DELETE", f"/orders/{broker_order_id}{query}")
        return {"broker_order_id": broker_order_id, "status": "canceled"}

    def get_order(self, broker_order_id: str, symbol: str | None = None) -> dict:
        query = f"?symbol={urllib.parse.quote(symbol)}" if symbol else ""
        raw = self._request("GET", f"/orders/{broker_order_id}{query}")
        if not isinstance(raw, dict):
            raw = {}
        status = str(raw.get("status", "submitted"))
        if status not in {"filled", "canceled", "rejected", "submitted", "pending"}:
            status = "submitted"
        return {
            "broker_order_id": str(raw.get("broker_order_id") or raw.get("id") or broker_order_id),
            "status": status,
            "filled_quantity": _decimal(raw.get("filled_quantity")),
            "filled_price": _decimal(raw.get("filled_price")) if raw.get("filled_price") else None,
        }


def get_adapter(connection):
    credentials = decrypt_credentials(connection.encrypted_credentials)
    if connection.provider == "simulated":
        return SimulatedBrokerAdapter(connection, credentials)
    if connection.provider == "coinbase":
        return CoinbaseBrokerAdapter(connection, credentials)
    if connection.provider == "alpaca":
        return AlpacaBrokerAdapter(connection, credentials)
    if connection.provider == "binance":
        return BinanceBrokerAdapter(connection, credentials)
    if connection.provider == "interactive_brokers":
        return InteractiveBrokersAdapter(connection, credentials)
    if connection.provider == "mt5_bridge":
        return MT5BridgeAdapter(connection, credentials)
    raise BrokerError(f"Unsupported broker provider: {connection.provider}.")
