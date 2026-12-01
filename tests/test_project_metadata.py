from __future__ import annotations

import tomllib
from pathlib import Path


def test_runtime_dependencies_support_current_mcp_api():
    project = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]

    assert "mcp[cli]>=1.2.0,<2" in project["dependencies"]


def test_intel_macos_uses_wheel_backed_numba_for_legacy_python():
    project = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]

    assert (
        "numba<0.62; sys_platform == 'darwin' and platform_machine == 'x86_64' "
        "and python_version < '3.13'"
    ) in project["dependencies"]


def test_modern_madmom_stays_optional_and_pinned():
    project = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )

    assert not any(dep.startswith("madmom") for dep in project["project"]["dependencies"])
    beat_dependencies = project["project"]["optional-dependencies"]["beats"]
    assert len(beat_dependencies) == 1
    dependency, marker = beat_dependencies[0].split(";", 1)
    assert dependency.strip() == (
        "madmom-modern @ https://github.com/imcmurray/madmom-modern/archive/"
        "df718c704a3b460ac6c61b7e61663a0436b91bda.tar.gz"
    )
    assert marker.strip() == "sys_platform != 'darwin' or platform_machine != 'x86_64'"


def test_optional_torch_features_use_secure_versions_on_supported_platforms():
    project = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )

    optional_dependencies = project["project"]["optional-dependencies"]
    platform_marker = "sys_platform != 'darwin' or platform_machine != 'x86_64'"
    assert optional_dependencies["separation"] == [
        f"demucs>=4.1.0; {platform_marker}",
        f"torch>=2.13.0; {platform_marker}",
    ]
    assert optional_dependencies["lyrics"] == [
        f"openai-whisper>=20230918; {platform_marker}",
        f"torch>=2.13.0; {platform_marker}",
    ]

    assert (
        "numpy>=2; sys_platform == 'darwin' and platform_machine == 'x86_64' "
        "and python_version >= '3.13'"
    ) in project["project"]["dependencies"]
