"""Minimal Python client for the Aegis API using the standard library."""

import json
import urllib.request
from typing import Any


class AegisClient:
    def __init__(self, base_url: str, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read().decode("utf-8"))

    def list_workspaces(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/workspaces/")

    def list_backtests(self, workspace_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/backtests/")

    def submit_backtest(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/backtests/", payload)

    def get_usage(self, workspace_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/usage/")

    def list_alerts(self, workspace_id: str, status: str = "open") -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/alerts/?status={status}")

    def list_audit_events(self, workspace_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/audit/?limit={limit}")

    def get_notification_settings(self, workspace_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/notifications/")

    def list_paper_accounts(self, workspace_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/paper/accounts/")

    def place_paper_order(self, workspace_id: str, account_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST", f"/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/", payload
        )