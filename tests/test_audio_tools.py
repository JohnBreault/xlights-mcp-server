from __future__ import annotations

import inspect

import pytest

from xlights_mcp import server
from xlights_mcp.audio import analyzer, beats, cache, spectrum, structure
from xlights_mcp.audio.structure import SongSection
from xlights_mcp.config import AudioConfig, ServerConfig

TOOLS = ["analyze_song", "get_beat_map", "get_energy_profile", "get_song_structure"]


async def test_audio_tool_registration_and_signatures():
    registered = {tool.name: tool for tool in await server.mcp.list_tools()}
    for name in TOOLS:
        assert list(inspect.signature(getattr(server, name)).parameters) == ["mp3_path"]
        assert registered[name].inputSchema["required"] == ["mp3_path"]


@pytest.mark.parametrize("name", TOOLS)
def test_missing_audio_returns_error(name, tmp_path):
    assert "error" in getattr(server, name)(str(tmp_path / "missing.wav"))


def test_undecodable_audio_returns_error(tmp_path, monkeypatch):
    path = tmp_path / "bad.wav"
    path.write_bytes(b"not an audio file")
    monkeypatch.setattr(
        server, "_config", ServerConfig(audio=AudioConfig(cache_dir=tmp_path / "cache"))
    )
    assert "error" in server.get_energy_profile(str(path))


@pytest.mark.parametrize(
    ("tool", "module", "function"),
    [
        ("analyze_song", analyzer, "full_analysis"),
        ("get_beat_map", beats, "detect_beats"),
        ("get_energy_profile", spectrum, "analyze_spectrum"),
        ("get_song_structure", structure, "detect_structure"),
    ],
)
def test_analysis_failures_are_explicit(tool, module, function, tmp_path, monkeypatch, caplog):
    path = tmp_path / "bad.wav"
    path.write_bytes(b"invalid audio")
    monkeypatch.setattr(
        server, "_config", ServerConfig(audio=AudioConfig(cache_dir=tmp_path / "cache"))
    )

    def fail(*args, **kwargs):
        raise ValueError("cannot decode")

    monkeypatch.setattr(module, function, fail)
    assert "cannot decode" in getattr(server, tool)(str(path))["error"]
    assert "failed for" in caplog.text


@pytest.mark.parametrize(
    ("tool", "module", "function", "result", "required"),
    [
        (
            "get_beat_map",
            beats,
            "detect_beats",
            beats.BeatMap(),
            {"tempo", "beat_times", "downbeat_times", "onset_times", "beats_per_bar"},
        ),
        (
            "get_energy_profile",
            spectrum,
            "analyze_spectrum",
            spectrum.SpectrumAnalysis(),
            {"duration_seconds", "rms_energy", "rms_times", "bands", "dynamic_range"},
        ),
        ("get_song_structure", structure, "detect_structure", [], {"sections"}),
    ],
)
def test_tools_preserve_response_keys_and_use_configured_rate(
    tool, module, function, result, required, tmp_path, monkeypatch
):
    path = tmp_path / "song.wav"
    path.touch()
    monkeypatch.setattr(
        server,
        "_config",
        ServerConfig(audio=AudioConfig(cache_dir=tmp_path / "cache", sample_rate=16000)),
    )
    calls = []

    def analyze(path, sr):
        calls.append(sr)
        return result

    monkeypatch.setattr(module, function, analyze)
    assert required <= getattr(server, tool)(str(path)).keys()
    assert calls == [16000]


def test_get_beat_map_returns_cached_core_without_decoding(tmp_path, monkeypatch):
    path = tmp_path / "song.wav"
    path.touch()
    cache_dir = tmp_path / "cache"
    audio_cfg = AudioConfig(cache_dir=cache_dir, sample_rate=22050, use_madmom=False)
    monkeypatch.setattr(server, "_config", ServerConfig(audio=audio_cfg))
    cached_beats = beats.BeatMap(tempo=99.0, beat_times=[0.1, 0.2])
    key = cache.cache_key(path, audio_cfg.sample_rate, use_madmom=audio_cfg.use_madmom)
    cache.save_core(
        cache_dir,
        key,
        cache.CoreAnalysis(beats=cached_beats, spectrum=spectrum.SpectrumAnalysis(), sections=[]),
    )
    decode_calls = []

    def fail_detect(*args, **kwargs):
        decode_calls.append(True)
        raise AssertionError("detect_beats should not run on cache hit")

    monkeypatch.setattr(beats, "detect_beats", fail_detect)
    result = server.get_beat_map(str(path))
    assert decode_calls == []
    assert result["tempo"] == 99.0
    assert result["beat_times"] == [0.1, 0.2]


def test_get_song_structure_returns_cached_core_without_decoding(tmp_path, monkeypatch):
    path = tmp_path / "song.wav"
    path.touch()
    cache_dir = tmp_path / "cache"
    audio_cfg = AudioConfig(cache_dir=cache_dir, sample_rate=22050, use_madmom=False)
    monkeypatch.setattr(server, "_config", ServerConfig(audio=audio_cfg))
    cached_sections = [SongSection(label="chorus", start_time=0.0, end_time=1.0)]
    key = cache.cache_key(path, audio_cfg.sample_rate, use_madmom=audio_cfg.use_madmom)
    cache.save_core(
        cache_dir,
        key,
        cache.CoreAnalysis(
            beats=beats.BeatMap(), spectrum=spectrum.SpectrumAnalysis(), sections=cached_sections
        ),
    )
    decode_calls = []

    def fail_detect(*args, **kwargs):
        decode_calls.append(True)
        raise AssertionError("detect_structure should not run on cache hit")

    monkeypatch.setattr(structure, "detect_structure", fail_detect)
    result = server.get_song_structure(str(path))
    assert decode_calls == []
    assert result["sections"][0]["label"] == "chorus"


def test_get_beat_map_forwards_use_madmom_on_cache_miss(tmp_path, monkeypatch):
    path = tmp_path / "song.wav"
    path.touch()
    audio_cfg = AudioConfig(cache_dir=tmp_path / "cache", use_madmom=True)
    monkeypatch.setattr(server, "_config", ServerConfig(audio=audio_cfg))
    calls = []

    def detect(path, sr, use_madmom=False):
        calls.append(use_madmom)
        return beats.BeatMap()

    monkeypatch.setattr(beats, "detect_beats", detect)
    server.get_beat_map(str(path))
    assert calls == [True]


def test_get_song_structure_forwards_use_madmom_on_cache_miss(tmp_path, monkeypatch):
    path = tmp_path / "song.wav"
    path.touch()
    audio_cfg = AudioConfig(cache_dir=tmp_path / "cache", use_madmom=True)
    monkeypatch.setattr(server, "_config", ServerConfig(audio=audio_cfg))
    calls = []

    def detect(path, sr, use_madmom=False):
        calls.append(use_madmom)
        return []

    monkeypatch.setattr(structure, "detect_structure", detect)
    server.get_song_structure(str(path))
    assert calls == [True]


def test_server_cache_lookup_separates_use_madmom_entries(tmp_path, monkeypatch):
    path = tmp_path / "song.wav"
    path.touch()
    cache_dir = tmp_path / "cache"
    librosa_key = cache.cache_key(path, 22050, use_madmom=False)
    cache.save_core(
        cache_dir,
        librosa_key,
        cache.CoreAnalysis(
            beats=beats.BeatMap(tempo=100.0, rhythm_method="librosa"),
            spectrum=spectrum.SpectrumAnalysis(),
            sections=[SongSection(label="verse", start_time=0.0, end_time=1.0)],
        ),
    )
    madmom_key = cache.cache_key(path, 22050, use_madmom=True)
    cache.save_core(
        cache_dir,
        madmom_key,
        cache.CoreAnalysis(
            beats=beats.BeatMap(tempo=128.0, rhythm_method="madmom"),
            spectrum=spectrum.SpectrumAnalysis(),
            sections=[SongSection(label="chorus", start_time=0.0, end_time=1.0)],
        ),
    )
    monkeypatch.setattr(
        server,
        "_config",
        ServerConfig(audio=AudioConfig(cache_dir=cache_dir, sample_rate=22050, use_madmom=True)),
    )

    beat_result = server.get_beat_map(str(path))
    structure_result = server.get_song_structure(str(path))

    assert beat_result["tempo"] == 128.0
    assert beat_result["rhythm_method"] == "madmom"
    assert structure_result["sections"][0]["label"] == "chorus"
