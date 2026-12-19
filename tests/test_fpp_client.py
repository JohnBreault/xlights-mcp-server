"""Tests for FPP playlist requests."""

import httpx
import pytest

from xlights_mcp.config import FPPConfig
from xlights_mcp.fpp import client


@pytest.mark.parametrize(
    ("name", "encoded"),
    [
        ("Playlist", "Playlist"),
        ("What?", "What%3F"),
        ("Show #2", "Show%20%232"),
        ("a/b", "a%2Fb"),
        ("a/../b", "a%2F..%2Fb"),
        (".", "%2E"),
        ("..", "%2E%2E"),
        ("%2F", "%252F"),
        ("Café", "Caf%C3%A9"),
    ],
)
def test_start_playlist_escapes_name_in_request(name, encoded, monkeypatch):
    requests = []

    def get(url, timeout):
        request = httpx.Request("GET", url)
        requests.append((request, timeout))
        return httpx.Response(200, json={"success": True}, request=request)

    monkeypatch.setattr(client.httpx, "get", get)
    config = FPPConfig(host="fpp.example", port=8080, timeout=5)

    assert client.start_playlist(config, name) == {"success": True}
    request, timeout = requests[0]
    assert request.url.raw_path == f"/api/playlist/{encoded}/start/0".encode()
    assert timeout == 5


def test_start_playlist_repeat(monkeypatch):
    requests = []

    def get(url, timeout):
        request = httpx.Request("GET", url)
        requests.append(request)
        return httpx.Response(200, json={"success": True}, request=request)

    monkeypatch.setattr(client.httpx, "get", get)

    assert client.start_playlist(FPPConfig(), "What?", repeat=True) == {"success": True}
    assert requests[0].url.raw_path == b"/api/playlist/What%3F/start/1"
