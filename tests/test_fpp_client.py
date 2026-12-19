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

    def get(url, timeout, auth):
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

    def get(url, timeout, auth):
        request = httpx.Request("GET", url)
        requests.append(request)
        return httpx.Response(200, json={"success": True}, request=request)

    monkeypatch.setattr(client.httpx, "get", get)

    assert client.start_playlist(FPPConfig(), "What?", repeat=True) == {"success": True}
    assert requests[0].url.raw_path == b"/api/playlist/What%3F/start/1"


@pytest.mark.parametrize(
    ("operation", "path", "response"),
    [
        (lambda config: client.start_playlist(config, "Show"), "/api/playlist/Show/start/0",
         "Playlist Starting"),
        (client.stop_playback, "/api/playlists/stop", "Stopped"),
    ],
)
def test_playback_accepts_plain_text(operation, path, response, monkeypatch):
    def handle(request):
        assert request.url.path == path
        return httpx.Response(200, text=response)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(client.httpx, "get", http.get)
        assert operation(FPPConfig()) == {"success": True, "response": response}


def test_get_preserves_json_response(monkeypatch):
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "idle"}))
    ) as http:
        monkeypatch.setattr(client.httpx, "get", http.get)
        assert client.get_fpp_status(FPPConfig(host="player")) == {
            "connected": True,
            "host": "player",
            "status": {"status": "idle"},
        }


def test_get_plain_text_http_error_is_not_success(monkeypatch):
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(500, text="Failed"))
    ) as http:
        monkeypatch.setattr(client.httpx, "get", http.get)
        result = client.stop_playback(FPPConfig())

    assert "error" in result
    assert "500" in result["error"]
