"""Sequence generation is independent of Python's process hash seed."""

from __future__ import annotations

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from xlights_mcp.audio.analyzer import SongAnalysis
from xlights_mcp.audio.beats import BeatMap
from xlights_mcp.audio.lyrics import LyricTrack
from xlights_mcp.audio.structure import SongSection
from xlights_mcp.sequencer import engine
from xlights_mcp.xlights.models import LightModel, ModelGroup, ShowConfig


@pytest.mark.parametrize("configured", [True, False])
def test_tied_group_category_uses_first_member(tmp_path, configured):
    models = [
        LightModel(name="Props 1", display_as="Tree"),
        LightModel(name="Props 2", display_as="Arches"),
    ]
    groups = [ModelGroup(name="Props", members=[m.name for m in models])] if configured else []
    show = ShowConfig(show_path=str(tmp_path), show_name="test", models=models, model_groups=groups)

    _, _, categories = engine._detect_model_groups(models, show)

    assert list(categories.values()) == ["tree"]


def test_seed_uses_utf8_crc32():
    assert engine._seed("123456789") == 0xCBF43926
    assert engine._seed("é") == 0x0E048D3E


def test_sequence_is_identical_across_hash_seeds(tmp_path):
    outputs = []
    for seed in ("1", "2", "3"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run(
            [sys.executable, __file__, str(tmp_path)],
            env=env,
            check=True,
            capture_output=True,
        )
        outputs.append(result.stdout)

    assert outputs[0] == outputs[1] == outputs[2]
    root = ET.fromstring(outputs[0])
    assert root.findall("./ColorPalettes/ColorPalette")
    assert root.findall(".//Effect[@name='Faces']")
    assert root.findall(".//Element[@name='Props 1']/EffectLayer/Effect")


def _generate_fixture(show_path: Path) -> bytes:
    models = [
        LightModel(name="Props 1", display_as="Tree"),
        LightModel(name="Props 2", display_as="Arches"),
        LightModel(name="Eaves", display_as="Single Line"),
        LightModel(name="Chanteuse", display_as="Custom", face_definitions=["Face"]),
    ]
    show = ShowConfig(
        show_path=str(show_path),
        show_name="test",
        models=models,
        model_groups=[ModelGroup(name="Mixed", members=["Props 1", "Props 2"])],
    )
    beats = [i * 0.5 for i in range(64)]
    analysis = SongAnalysis(
        file_path="chanson-é.mp3",
        file_name="chanson-é.mp3",
        duration_seconds=32,
        beats=BeatMap(tempo=120, beat_times=beats, downbeat_times=beats[::4]),
        sections=[
            SongSection(label="verse", start_time=i * 4, end_time=(i + 1) * 4, energy_level=0.5)
            for i in range(8)
        ],
    )
    engine._try_extract_vocal_tracks = lambda _: [LyricTrack(track_name="Vocals", available=True)]
    result = engine._generate_auto(
        analysis, show, show_path / "chanson-é.mp3", None, "christmas", {"all": "Vocals"}
    )
    return Path(result["output_path"]).read_bytes()


if __name__ == "__main__":
    sys.stdout.buffer.write(_generate_fixture(Path(sys.argv[1])))
