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