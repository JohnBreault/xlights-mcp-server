"""Unit tests for the generator module (XML cloning, naming, writing)."""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

from xlights_mcp.remapper.generator import (
    _clone_and_remap_tree,
    generate_remapped_sequence,
    next_remapped_path,
)
from xlights_mcp.remapper.importer import parse_xsq
from xlights_mcp.remapper.models import (
    MappingReport,
    MatchRule,
    ModelMapping,
    UnmatchedModel,
)

FIXTURES = Path(__file__).parent / "fixtures" / "remapping"


# ---------------------------------------------------------------------------
# next_remapped_path  (T012)
# ---------------------------------------------------------------------------


class TestNextRemappedPath:
    def test_first_remapped(self, tmp_path):
        result = next_remapped_path("TestSong", tmp_path)
        assert result.name == "TestSong (remapped 1).xsq"

    def test_increments(self, tmp_path):
        (tmp_path / "TestSong (remapped 1).xsq").touch()
        result = next_remapped_path("TestSong", tmp_path)
        assert result.name == "TestSong (remapped 2).xsq"

    def test_skips_gaps(self, tmp_path):
        (tmp_path / "TestSong (remapped 1).xsq").touch()
        (tmp_path / "TestSong (remapped 3).xsq").touch()
        result = next_remapped_path("TestSong", tmp_path)
        assert result.name == "TestSong (remapped 4).xsq"

    def test_ignores_other_files(self, tmp_path):
        (tmp_path / "OtherSong (remapped 5).xsq").touch()
        result = next_remapped_path("TestSong", tmp_path)
        assert result.name == "TestSong (remapped 1).xsq"

    @pytest.mark.parametrize(
        ("title", "safe_title"),
        [
            ("Song [Live]", "Song [Live]"),
            ("Star Wars: Live", "Star Wars_ Live"),
            ("AC/DC", "AC_DC"),
            ('What? * " < > | \\', "What_ _ _ _ _ _ _"),
            ("Control\x00\x1f", "Control__"),
            ("  Song. ", "Song"),
            (" . ", "Sequence"),
        ],
    )
    def test_safe_titles_increment(self, tmp_path, title, safe_title):
        first = next_remapped_path(title, tmp_path)
        assert first == tmp_path / f"{safe_title} (remapped 1).xsq"
        first.write_bytes(b"first")

        second = next_remapped_path(title, tmp_path)
        assert second == tmp_path / f"{safe_title} (remapped 2).xsq"
        second.write_bytes(b"second")
        assert first.read_bytes() == b"first"

    def test_sanitized_titles_share_numbering(self, tmp_path):
        (tmp_path / "AC_DC (remapped 3).xsq").touch()
        assert next_remapped_path("AC/DC", tmp_path).name == "AC_DC (remapped 4).xsq"

    def test_skips_case_insensitive_collisions(self, tmp_path, monkeypatch):
        (tmp_path / "AC_DC (remapped 3).xsq").touch()
        (tmp_path / "ac_dc (remapped 4).xsq").touch()
        (tmp_path / "ac_dc (remapped 5).xsq").touch()
        original_exists = Path.exists

        def case_insensitive_exists(path):
            return original_exists(path) or (
                path.parent == tmp_path
                and any(entry.name.casefold() == path.name.casefold() for entry in tmp_path.iterdir())
            )

        monkeypatch.setattr(Path, "exists", case_insensitive_exists)
        assert next_remapped_path("AC/DC", tmp_path).name == "AC_DC (remapped 6).xsq"

    def test_brackets_match_literal_title_only(self, tmp_path):
        (tmp_path / "Song L (remapped 9).xsq").touch()
        (tmp_path / "Song [Live] (remapped 2).xsq").touch()
        assert next_remapped_path("Song [Live]", tmp_path).name == "Song [Live] (remapped 3).xsq"


# ---------------------------------------------------------------------------
# _clone_and_remap_tree  (T011)
# ---------------------------------------------------------------------------


class TestCloneAndRemapTree:
    def test_preserves_original(self):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        mappings = [
            ModelMapping(
                imported_name="Mega Tree",
                user_name="My Tree",
                rule=MatchRule.EXACT_NAME,
            )
        ]
        _clone_and_remap_tree(root, mappings, set())
        # Original should be unchanged
        display = root.find("DisplayElements")
        names = [e.get("name") for e in display if e.get("type") == "model"]
        assert "Mega Tree" in names

    def test_renames_in_display_elements(self):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        mappings = [
            ModelMapping(
                imported_name="Mega Tree",
                user_name="My Big Tree",
                rule=MatchRule.EXACT_NAME,
            )
        ]
        new_root = _clone_and_remap_tree(root, mappings, set())
        display = new_root.find("DisplayElements")
        names = [e.get("name") for e in display if e.get("type") == "model"]
        assert "My Big Tree" in names
        assert "Mega Tree" not in names

    def test_renames_in_element_effects(self):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        mappings = [
            ModelMapping(
                imported_name="Arch Left",
                user_name="Arch Right",
                rule=MatchRule.EXACT_NAME,
            )
        ]
        new_root = _clone_and_remap_tree(root, mappings, set())
        effects = new_root.find("ElementEffects")
        model_names = [
            e.get("name") for e in effects if e.get("type") == "model"
        ]
        assert "Arch Right" in model_names

    def test_removes_unmatched(self):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        new_root = _clone_and_remap_tree(root, [], {"Snowflake 1"})
        display = new_root.find("DisplayElements")
        names = [e.get("name") for e in display if e.get("type") == "model"]
        assert "Snowflake 1" not in names

    def test_preserves_timing_tracks(self):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        new_root = _clone_and_remap_tree(root, [], set())
        effects = new_root.find("ElementEffects")
        timing_names = [
            e.get("name") for e in effects if e.get("type") == "timing"
        ]
        assert "Lyrics" in timing_names

    def test_remaps_faces_definition_without_changing_shared_effect(self):
        root = etree.fromstring(
            b"""<xsequence>
              <EffectDB>
                <Effect>E_CHOICE_Faces_FaceDefinition=Source Face,Name=Faces</Effect>
              </EffectDB>
              <DisplayElements><Element type="model" name="Imported Singer"/></DisplayElements>
              <ElementEffects>
                <Element type="model" name="Imported Singer">
                  <EffectLayer><Effect ref="0"/></EffectLayer>
                </Element>
                <Element type="model" name="Other Model">
                  <EffectLayer><Effect ref="0"/></EffectLayer>
                </Element>
              </ElementEffects>
            </xsequence>"""
        )
        mapping = ModelMapping(
            imported_name="Imported Singer",
            user_name="My Singer",
            rule=MatchRule.EXACT_NAME,
            target_face_definition="Target Face",
        )

        remapped = _clone_and_remap_tree(root, [mapping], set())
        effects = remapped.find("ElementEffects")
        mapped_effect = effects.find("./Element[@name='My Singer']/EffectLayer/Effect")
        other_effect = effects.find("./Element[@name='Other Model']/EffectLayer/Effect")

        assert mapped_effect.get("ref") == "1"
        assert other_effect.get("ref") == "0"
        assert remapped.find("EffectDB/Effect").text.startswith(
            "E_CHOICE_Faces_FaceDefinition=Source Face"
        )
        assert remapped.find("EffectDB/Effect[2]").text.startswith(
            "E_CHOICE_Faces_FaceDefinition=Target Face"
        )


# ---------------------------------------------------------------------------
# generate_remapped_sequence  (T013, T017)
# ---------------------------------------------------------------------------


class TestGenerateRemappedSequence:
    def test_writes_valid_xml(self, tmp_path):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        report = MappingReport(
            mappings=[
                ModelMapping(
                    imported_name="Mega Tree",
                    user_name="My Tree",
                    rule=MatchRule.EXACT_NAME,
                )
            ],
            unmatched_imported=[
                UnmatchedModel(name="Arch Left", source="imported", reason="No match"),
                UnmatchedModel(name="Snowflake 1", source="imported", reason="No match"),
            ],
            total_imported_models=3,
            total_user_models=1,
            total_matched=1,
            match_rule_distribution={"exact_name": 1},
        )
        output_path, _, _ = generate_remapped_sequence(
            root, report, tmp_path, base_name="TestSong"
        )
        assert output_path.exists()
        # Verify it's valid XML
        parsed = etree.parse(str(output_path))
        assert parsed.getroot().tag == "xsequence"

    def test_incremented_naming(self, tmp_path):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        report = MappingReport(
            mappings=[],
            total_imported_models=0,
            total_user_models=0,
            total_matched=0,
            match_rule_distribution={},
        )
        path1, _, _ = generate_remapped_sequence(
            root, report, tmp_path, base_name="Song"
        )
        assert path1.name == "Song (remapped 1).xsq"

        path2, _, _ = generate_remapped_sequence(
            root, report, tmp_path, base_name="Song"
        )
        assert path2.name == "Song (remapped 2).xsq"

    @pytest.mark.parametrize(
        ("song_title", "safe_title"),
        [("Song [Live]", "Song [Live]"), ("AC/DC", "AC_DC"), ("Star Wars: Live", "Star Wars_ Live")],
    )
    def test_song_title_produces_safe_incremented_files(self, tmp_path, song_title, safe_title):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        root.find("head/song").text = song_title
        report = MappingReport(
            mappings=[],
            total_imported_models=0,
            total_user_models=0,
            total_matched=0,
            match_rule_distribution={},
        )

        first, _, _ = generate_remapped_sequence(root, report, tmp_path)
        second, _, _ = generate_remapped_sequence(root, report, tmp_path)

        assert first == tmp_path / f"{safe_title} (remapped 1).xsq"
        assert second == tmp_path / f"{safe_title} (remapped 2).xsq"
        assert etree.parse(str(first)).findtext("head/song") == song_title
        assert etree.parse(str(second)).findtext("head/song") == song_title

    @pytest.mark.parametrize("song_title", ["", "Sequence", "Untitled"])
    def test_falls_back_to_import_filename(self, tmp_path, song_title):
        _, root = parse_xsq(FIXTURES / "minimal_sequence.xsq")
        root.find("head/song").text = song_title
        report = MappingReport(
            mappings=[],
            total_imported_models=0,
            total_user_models=0,
            total_matched=0,
            match_rule_distribution={},
        )

        output_path, _, _ = generate_remapped_sequence(
            root, report, tmp_path, fallback_name="Imported Filename"
        )

        assert output_path.name == "Imported Filename (remapped 1).xsq"
