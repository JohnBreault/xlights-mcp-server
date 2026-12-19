"""Unit tests for show folder parsing helpers."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from lxml import etree

from xlights_mcp.xlights.show import load_model_groups, load_show_models, model_pixel_count


class TestModelPixelCount:
    def test_pixel_count_attribute(self):
        m = ET.fromstring('<model name="Cane" PixelCount="99" parm1="21" parm2="47"/>')
        assert model_pixel_count(m) == 99

    def test_legacy_parm_attributes(self):
        m = ET.fromstring('<model name="Eaves" DisplayAs="Single Line" parm1="1" parm2="47"/>')
        assert model_pixel_count(m) == 47

    def test_xlights_2026_strings_and_nodes(self):
        # xLights 2026 layouts drop parm1/parm2 for string-based models
        m = ET.fromstring(
            '<model name="Eaves" DisplayAs="Single Line" NumStrings="1" NodesPerString="47"/>'
        )
        assert model_pixel_count(m) == 47

    def test_xlights_2026_poly_line(self):
        m = ET.fromstring(
            '<model name="Roof" DisplayAs="Poly Line" PolyStrings="1" NodesPerString="332"/>'
        )
        assert model_pixel_count(m) == 332

    @pytest.mark.parametrize("parse", [ET.fromstring, etree.fromstring])
    @pytest.mark.parametrize(
        ("attributes", "expected"),
        [
            ('NumArches="1" NodesPerArch="30"', 30),
            ('NumArches="3" NodesPerArch="30"', 90),
            ('NumArches="bad" NodesPerArch="30"', 0),
            ('TopNodes="36" SideNodes="24" BottomNodes="36"', 120),
            ('TopNodes="36" SideNodes="24" BottomNodes="84"', 168),
            ('TopNodes="bad" SideNodes="24" BottomNodes="36"', 84),
        ],
    )
    def test_xlights_2026_special_layouts(self, parse, attributes, expected):
        display_as = "Arches" if "NumArches" in attributes else "Window Frame"
        m = parse(f'<model DisplayAs="{display_as}" {attributes}/>')
        assert model_pixel_count(m) == expected

    def test_lxml_element(self):
        m = etree.fromstring('<model name="Arch" NumStrings="4" NodesPerString="50"/>')
        assert model_pixel_count(m) == 200

    def test_no_size_attributes(self):
        assert model_pixel_count(ET.fromstring('<model name="X"/>')) == 0

    def test_non_numeric_falls_through(self):
        m = ET.fromstring('<model name="X" PixelCount="" parm1="a" parm2="2" NumStrings="2" NodesPerString="3"/>')
        assert model_pixel_count(m) == 6

    @pytest.mark.parametrize("parse", [ET.fromstring, etree.fromstring])
    @pytest.mark.parametrize(
        ("attributes", "expected"),
        [
            ('CustomModelCompressed="1,0,0;100,2,3;4,1000,2000,1"', 100),
            ('PixelCount="370" CustomModelCompressed="1,0,0;373,1,1"', 373),
            ('CustomModelCompressed="3,0,0;7,0,0;5,0,1"', 7),
            ('CustomModelCompressed="99,0,0;2,0,0;5,0,1"', 5),
            ('CustomModel="1,,5;3,2,|7,4,"', 7),
            ('CustomModel="99" CustomModelCompressed="1,0,0;4,1,1"', 4),
            ('PixelCount="42" CustomModelCompressed="bad;999,1;-5,0,0;6,-1,0"', 42),
            ('CustomModel="1,,8" CustomModelCompressed="bad"', 8),
            ('PixelCount="12" CustomModel=",;|"', 12),
            ('CustomModelCompressed="bad"', 0),
        ],
    )
    def test_custom_model_grid(self, parse, attributes, expected):
        m = parse(f'<model DisplayAs="Custom" {attributes}/>')
        assert model_pixel_count(m) == expected

    def test_non_custom_grid_does_not_override_attributes(self):
        m = ET.fromstring(
            '<model DisplayAs="Single Line" PixelCount="12" CustomModelCompressed="99,0,0"/>'
        )
        assert model_pixel_count(m) == 12

    def test_load_show_models_custom_grid(self, tmp_path):
        (tmp_path / "xlights_rgbeffects.xml").write_text(
            '<xrgb><models><model name="Snowman" DisplayAs="Custom" '
            'PixelCount="99" CustomModelCompressed="1,0,0;100,1,2"/>'
            '</models></xrgb>'
        )
        assert load_show_models(tmp_path)[0].pixel_count == 100


class TestLoadShowModels:
    def test_submodels_are_listed_under_their_parents(self, tmp_path, monkeypatch):
        from xlights_mcp import server
        from xlights_mcp.config import ServerConfig

        (tmp_path / "xlights_rgbeffects.xml").write_text(
            '<xrgb><models>'
            '<model name="Snowflake">'
            '<subModel name="Arm 1"/><subModel name="Ring 1"/><subModel/>'
            '<strandNames name="strands"/><nodeNames name="nodes"/>'
            '<faceInfo Name="Singing"/><ControllerConnection/>'
            '</model>'
            '<model name="Window"><subModel name="Frame"/></model>'
            '<model name="Empty"/>'
            '</models></xrgb>'
        )
        monkeypatch.setattr(
            server, "_config", ServerConfig(show_folders={"show": str(tmp_path)}, active_show="show")
        )

        result = server.list_models()
        assert result["model_count"] == 3
        assert [model["submodels"] for model in result["models"]] == [
            [
                {"name": "Arm 1", "parent": "Snowflake"},
                {"name": "Ring 1", "parent": "Snowflake"},
            ],
            [{"name": "Frame", "parent": "Window"}],
            [],
        ]
        assert result["models"][0]["face_definitions"] == ["Singing"]


class TestLoadModelGroups:
    def test_groups_in_modelgroups_section(self, tmp_path):
        (tmp_path / "xlights_rgbeffects.xml").write_text(
            '<xrgb><models><model name="A"/><model name="B"/></models>'
            '<modelGroups><modelGroup name="All" models="A, B" GridSize="400"/></modelGroups></xrgb>'
        )
        groups = load_model_groups(tmp_path)
        assert [(g.name, g.members) for g in groups] == [("All", ["A", "B"])]

    def test_groups_nested_under_models(self, tmp_path):
        (tmp_path / "xlights_rgbeffects.xml").write_text(
            '<xrgb><models><model name="A"/><modelGroup name="Nested" models="A"/></models></xrgb>'
        )
        assert [g.name for g in load_model_groups(tmp_path)] == ["Nested"]
