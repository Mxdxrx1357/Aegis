"""Minimal Python client for the Aegis API using the standard library."""

import json
import urllib.request
from typing import Any


class AegisClient:
    def __init__(self, base_url: str, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _raw_request(self, method: str, path: str) -> Any:
        url = f"{self.base_url}{path}"
        request = urllib.request.Request(url, method=method)
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        return urllib.request.urlopen(request)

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

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        return self._request(method, path, payload)

    def list_workspaces(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/workspaces/")

    def create_workspace(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/v1/workspaces/", payload)

    def list_instruments(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/instruments/")

    def list_backtests(self, workspace_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/backtests/")

    def get_backtest(self, workspace_id: str, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/backtests/{run_id}/")

    def submit_backtest(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/backtests/", payload)

    def submit_portfolio_backtest(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/backtests/portfolio/", payload)

    def submit_sweep(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/backtests/sweeps/", payload)

    def list_paper_accounts(self, workspace_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/paper/accounts/")

    def create_paper_account(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/paper/accounts/", payload)

    def list_reports(self, workspace_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/reports/")

    def get_sso_settings(self, workspace_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/sso/")

    def update_sso_settings(self, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/api/v1/workspaces/{workspace_id}/sso/", payload)

    def get_usage(self, workspace_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/usage/")

    def list_alerts(self, workspace_id: str, status: str = "open") -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/alerts/?status={status}")

    def list_audit_events(self, workspace_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/audit/?limit={limit}")

    def list_strategy_templates(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/strategy-templates/")

    def clone_strategy_from_template(
        self, workspace_id: str, template_id: str, name: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/workspaces/{workspace_id}/strategies/from-template/",
            {"template_id": template_id, "name": name},
        )

    def export_audit(self, workspace_id: str, export_format: str = "csv") -> str:
        response = self._raw_request(
            "GET", f"/api/v1/workspaces/{workspace_id}/audit/export/?format={export_format}"
        )
        with response:
            return response.read().decode("utf-8")

    def get_notification_settings(self, workspace_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/notifications/")

    def place_paper_order(self, workspace_id: str, account_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST", f"/api/v1/workspaces/{workspace_id}/paper/accounts/{account_id}/orders/", payload
        )