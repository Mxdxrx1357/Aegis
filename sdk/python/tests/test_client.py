import json
from unittest.mock import patch

from aegis.client import AegisClient


def test_list_workspaces():
    client = AegisClient("http://example.test", token="t")
    payload = [{"id": "1", "name": "Desk"}]
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.list_workspaces()
    assert result == payload


def test_get_usage():
    client = AegisClient("http://example.test", token="t")
    payload = {"backtests_used": 1, "backtests_limit": 10}
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.get_usage("w1")
    assert result == payload


def test_create_workspace():
    client = AegisClient("http://example.test", token="t")
    payload = {"id": "w1", "name": "Desk"}
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.create_workspace({"name": "Desk"})
    assert result == payload


def test_submit_backtest():
    client = AegisClient("http://example.test", token="t")
    payload = {"id": "run1"}
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.submit_backtest("w1", {"strategy_id": "s1"})
    assert result == payload


def test_place_paper_order():
    client = AegisClient("http://example.test", token="t")
    payload = {"id": "order1"}
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.place_paper_order("w1", "a1", {"symbol": "AAPL", "qty": 1})
    assert result == payload


def test_update_sso_settings():
    client = AegisClient("http://example.test", token="t")
    payload = {"provider": "google"}
    with patch("aegis.client.urllib.request.urlopen") as urlopen:
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps(payload).encode("utf-8")
        result = client.update_sso_settings("w1", payload)
    assert result == payload