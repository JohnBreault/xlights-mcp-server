"""Tests for FPP HTTP basic authentication."""

from __future__ import annotations

from base64 import b64encode
from pathlib import Path

import httpx
import pytest

from xlights_mcp import config as config_module
from xlights_mcp.config import FPPConfig, ServerConfig
from xlights_mcp.fpp import client
from xlights_mcp.fpp.upload import upload_sequence


@pytest.mark.parametrize(
    ("username", "password"),
    [(None, None), (None, "unused"), ("", "unused"), ("admin", None), ("admin", "example")],
)
def test_fpp_requests_use_configured_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, username: str | None, password: str | None
):
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(client.httpx, "get", http.get)
        monkeypatch.setattr(client.httpx, "post", http.post)
        config = FPPConfig(
            host="player", port=8080, timeout=12, username=username, password=password
        )
        fseq = tmp_path / "song.fseq"
        audio = tmp_path / "song.mp3"
        fseq.write_bytes(b"sequence")
        audio.write_bytes(b"audio")

        assert client._get(config, "/system/status") == {"ok": True}
        assert client._post(config, "/schedule/reload", {"reload": True}) == {"ok": True}
        assert upload_sequence(config, fseq, audio) == {
            "success": True,
            "fseq": {"uploaded": True, "name": "song.fseq"},
            "audio": {"uploaded": True, "name": "song.mp3"},
        }

    assert [(request.method, str(request.url)) for request in requests] == [
        ("GET", "http://player:8080/api/system/status"),
        ("POST", "http://player:8080/api/schedule/reload"),
        ("POST", "http://player:8080/api/sequence/song.fseq"),
        ("POST", "http://player:8080/api/file/music/song.mp3"),
    ]
    expected_auth = None
    if username:
        encoded = b64encode(f"{username}:{password or ''}".encode()).decode()
        expected_auth = f"Basic {encoded}"
    assert all(request.headers.get("Authorization") == expected_auth for request in requests)
    assert [request.extensions["timeout"]["read"] for request in requests] == [12, 12, 60, 60]
    assert requests[2].content == b"sequence"
    assert requests[3].content == b"audio"


def test_fpp_credentials_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_FILE", tmp_path / "config.json")
    config = ServerConfig(fpp=FPPConfig(username="admin", password="example"))

    config_module.save_config(config)
    loaded = config_module.load_config()

    assert loaded.fpp.username == "admin"
    assert loaded.fpp.password == "example"
