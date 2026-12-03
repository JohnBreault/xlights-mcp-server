"""MCP Server entry point for xLights Sequence Generator."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from xlights_mcp.config import load_config, save_config, ServerConfig

logger = logging.getLogger(__name__)

# Initialize MCP server
mcp = FastMCP(
    "xLights Sequence Generator",
    instructions="Analyze music and generate xLights light show sequences. "
    "Use list_shows/switch_show to manage show folders, analyze_song to analyze music, "
    "and create_sequence to generate .xsq files.",
)

# Global config — loaded at startup
_config: ServerConfig | None = None


def get_config() -> ServerConfig:
    """Get the current server configuration."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def _resolve_show(config: ServerConfig, show_name: str | None) -> dict | Path:
    """Resolve which show folder to use.

    Returns a Path on success, or a dict with action_required on ambiguity.
    """
    if show_name:
        show_path = config.get_show_path(show_name)
        if not show_path or not show_path.exists():
            return {
                "error": f"Show '{show_name}' not found.",
                "available_shows": config.list_shows(),
                "action_required": "Ask the user which show folder to use.",
            }
        return show_path

    shows = config.list_shows()
    if not shows:
        return {
            "error": "No show folders configured.",
            "action_required": "Ask the user for their xLights show directory and call add_show_folder.",
        }

    if len(shows) == 1:
        return config.get_show_path(shows[0])

    # Multiple shows — ask the user to choose
    return {
        "status": "show_selection_required",
        "available_shows": shows,
        "active_show": config.active_show,
        "action_required": (
            "Multiple show folders are configured. Ask the user which show "
            "this sequence should go into. Then call this tool again with "
            "the show_name parameter set."
        ),
    }


# ---------------------------------------------------------------------------
# Show Management Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def list_shows() -> dict:
    """List all configured xLights show folders.

    Returns the available show folders (e.g., Christmas, Halloween) and
    indicates which one is currently active.
    """
    config = get_config()
    if not config.show_folders:
        if config.detected_folders:
            detected = {}
            for name, path_str in config.detected_folders.items():
                path = Path(path_str).expanduser()
                detected[name] = str(path)
            return {
                "status": "setup_required",
                "detected_folders": detected,
                "action_required": (
                    "xLights show folders were detected at the paths listed above. "
                    "Ask the user if they'd like to use these, or provide their own show directory path. "
                    "Call add_show_folder with the path they choose."
                ),
            }
        return {
            "error": "No xLights show folders found.",
            "action_required": (
                "Ask the user for the full path to their xLights show directory. "
                "This is the folder that contains their xlights_rgbeffects.xml file. "
                "Once they provide it, call add_show_folder with the path."
            ),
        }
    shows = {}
    for name, path_str in config.show_folders.items():
        path = Path(path_str).expanduser()
        shows[name] = {
            "path": str(path),
            "exists": path.exists(),
            "active": name == config.active_show,
        }
    return {"shows": shows, "active": config.active_show}


@mcp.tool()
def add_show_folder(path: str, name: str | None = None) -> dict:
    """Add an xLights show folder by path.

    Use this to confirm a detected show folder or provide a custom path.
    The folder must contain an xlights_rgbeffects.xml file.

    Args:
        path: Full filesystem path to the xLights show folder
        name: Optional display name for the show (derived from folder name if omitted)
    """
    config = get_config()
    show_path = Path(path).expanduser().resolve()

    if not show_path.exists():
        return {"error": f"Path does not exist: {show_path}"}

    if not show_path.is_dir():
        return {"error": f"Path is not a directory: {show_path}"}

    if not (show_path / "xlights_rgbeffects.xml").exists():
        return {
            "error": f"Not a valid xLights show folder (missing xlights_rgbeffects.xml): {show_path}",
            "hint": "The show folder should contain xlights_rgbeffects.xml, which xLights creates automatically.",
        }

    show_name = name or show_path.name.lower()
    config.show_folders[show_name] = str(show_path)
    if not config.active_show:
        config.active_show = show_name
    config.detected_folders = {}
    save_config(config)

    global _config
    _config = config

    return {
        "success": True,
        "show_name": show_name,
        "path": str(show_path),
        "active": config.active_show == show_name,
    }


@mcp.tool()
def switch_show(show_name: str) -> dict:
    """Switch the active xLights show folder.

    Args:
        show_name: Name of the show to activate (e.g., "christmas", "halloween")
    """
    config = get_config()
    if show_name not in config.show_folders:
        return {
            "error": f"Unknown show '{show_name}'. Available: {config.list_shows()}"
        }

    config.active_show = show_name
    save_config(config)
    return {"active_show": show_name, "path": str(config.active_show_path)}


@mcp.tool()
def list_models() -> dict:
    """List all light models in the active xLights show.

    Returns model names, types, controller assignments, and channel info.
    """
    from xlights_mcp.xlights.show import load_show_models

    config = get_config()
    show_path = config.active_show_path
    if not show_path or not show_path.exists():
        return {
            "error": "No active show folder configured.",
            "action_required": "Ask the user for the path to their xLights show directory and call add_show_folder.",
        }

    models = load_show_models(show_path)
    return {
        "show": config.active_show,
        "model_count": len(models),
        "models": [m.model_dump() for m in models],
    }


@mcp.tool()
def list_controllers() -> dict:
    """List all controllers configured in the active xLights show.

    Returns controller names, IPs, protocols, and channel counts.
    """
    from xlights_mcp.xlights.show import load_show_controllers

    config = get_config()
    show_path = config.active_show_path
    if not show_path or not show_path.exists():
        return {
            "error": "No active show folder configured.",
            "action_required": "Ask the user for the path to their xLights show directory and call add_show_folder.",
        }

    controllers = load_show_controllers(show_path)
    return {
        "show": config.active_show,
        "controller_count": len(controllers),
        "controllers": [c.model_dump() for c in controllers],
    }


_SKIP_DIRS = {"Backup", "RenderCache", "__MACOSX", ".git"}


def _find_sequences(show_path: Path) -> list[Path]:
    """All .xsq files in the show folder and its subfolders, skipping backups/caches."""
    import fnmatch
    import os

    sequences: list[Path] = []
    for root, dirs, files in os.walk(show_path):
        dirs[:] = [name for name in dirs if name not in _SKIP_DIRS]
        sequences.extend(Path(root) / name for name in fnmatch.filter(files, "*.xsq"))
    return sorted(sequences)


@mcp.tool()
def list_sequences() -> dict:
    """List all sequences (.xsq files) in the active show folder."""
    config = get_config()
    show_path = config.active_show_path
    if not show_path or not show_path.exists():
        return {
            "error": "No active show folder configured.",
            "action_required": "Ask the user for the path to their xLights show directory and call add_show_folder.",
        }

    sequences = []
    for xsq in _find_sequences(show_path):
        sequences.append({"name": xsq.stem, "path": str(xsq)})
    return {
        "show": config.active_show,
        "sequence_count": len(sequences),
        "sequences": sequences,
    }


@mcp.tool()
def inspect_sequence(sequence_name: str) -> dict:
    """Inspect an existing xLights sequence file.

    Shows the song info, duration, models used, and effect summary.

    Args:
        sequence_name: Name of the sequence (without .xsq extension)
    """
    from xlights_mcp.xlights.xsq_reader import read_xsq_summary

    config = get_config()
    show_path = config.active_show_path
    if not show_path:
        return {"error": "No active show configured"}

    xsq_path = show_path / f"{sequence_name}.xsq"
    if not xsq_path.exists():
        matches = [p for p in _find_sequences(show_path) if p.stem == sequence_name]
        if not matches:
            return {"error": f"Sequence not found: {sequence_name}"}
        xsq_path = matches[0]

    return read_xsq_summary(xsq_path)


@mcp.tool()
def list_effects() -> dict:
    """List all available xLights effects with descriptions.

    Returns effect names, descriptions, and which model types they work best on.
    """
    from xlights_mcp.xlights.effects import get_effect_library

    return {"effects": get_effect_library()}


# ---------------------------------------------------------------------------
# Audio Analysis Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def analyze_song(mp3_path: str) -> dict:
    """Analyze a music file for light show sequencing.

    Performs full audio analysis: beat detection, song structure,
    frequency spectrum, energy profile, and optionally source separation.

    Args:
        mp3_path: Path to the .mp3 file to analyze
    """
    from xlights_mcp.audio.analyzer import full_analysis

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    config = get_config()
    try:
        analysis = full_analysis(path, config.audio)
    except Exception as exc:
        logger.exception("Audio analysis failed for %s", path)
        return {"error": f"Audio analysis failed: {exc}"}
    return analysis.model_dump()


@mcp.tool()
def get_song_structure(mp3_path: str) -> dict:
    """Get the verse/chorus/bridge structure of a song.

    Args:
        mp3_path: Path to the .mp3 file
    """
    from xlights_mcp.audio.cache import cache_key, load_core
    from xlights_mcp.audio.structure import detect_structure

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    try:
        audio_cfg = get_config().audio
        key = cache_key(path, audio_cfg.sample_rate, use_madmom=audio_cfg.use_madmom)
        core = load_core(audio_cfg.cache_dir, key)
        if core is not None:
            sections = core.sections
        elif audio_cfg.use_madmom:
            sections = detect_structure(path, sr=audio_cfg.sample_rate, use_madmom=True)
        else:
            sections = detect_structure(path, sr=audio_cfg.sample_rate)
    except Exception as exc:
        logger.exception("Structure analysis failed for %s", path)
        return {"error": f"Structure analysis failed: {exc}"}
    return {"sections": [s.model_dump() for s in sections]}


@mcp.tool()
def get_beat_map(mp3_path: str) -> dict:
    """Get beat and downbeat timestamps for a song.

    Args:
        mp3_path: Path to the .mp3 file
    """
    from xlights_mcp.audio.beats import detect_beats
    from xlights_mcp.audio.cache import cache_key, load_core

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    try:
        audio_cfg = get_config().audio
        key = cache_key(path, audio_cfg.sample_rate, use_madmom=audio_cfg.use_madmom)
        core = load_core(audio_cfg.cache_dir, key)
        if core is not None:
            result = core.beats
        elif audio_cfg.use_madmom:
            result = detect_beats(path, sr=audio_cfg.sample_rate, use_madmom=True)
        else:
            result = detect_beats(path, sr=audio_cfg.sample_rate)
    except Exception as exc:
        logger.exception("Beat analysis failed for %s", path)
        return {"error": f"Beat analysis failed: {exc}"}
    return result.model_dump()


@mcp.tool()
def get_energy_profile(mp3_path: str) -> dict:
    """Get energy and frequency band analysis for a song.

    Returns loudness curve and bass/mid/high energy over time.

    Args:
        mp3_path: Path to the .mp3 file
    """
    from xlights_mcp.audio.spectrum import analyze_spectrum

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    try:
        result = analyze_spectrum(path, sr=get_config().audio.sample_rate)
    except Exception as exc:
        logger.exception("Energy analysis failed for %s", path)
        return {"error": f"Energy analysis failed: {exc}"}
    return result.model_dump()


# ---------------------------------------------------------------------------
# Sequence Generation Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def create_sequence(
    mp3_path: str,
    mode: str = "auto",
    palette_hint: str | None = None,
    theme: str | None = None,
    vocal_assignments: dict[str, str] | None = None,
    show_name: str | None = None,
) -> dict:
    """Create an xLights sequence from a music file.

    Analyzes the audio and generates a .xsq file with effects placed on
    your light models according to the selected generation mode.

    Args:
        mp3_path: Path to the .mp3 file
        mode: Generation mode — "auto" (AI picks everything), "guided" (interactive),
              or "template" (apply saved recipes)
        palette_hint: Optional color hint (e.g., "red and green", "orange and purple")
        theme: Optional theme hint (e.g., "christmas", "halloween", "energetic")
        vocal_assignments: Optional mapping of model names to vocal track names.
            Use {"all": "<track_name>"} to assign one track to all singing models,
            or map individual models like {"Snowman": "Vocals", "Bulb Blue": "Full Mix Vocals"}.
            If omitted and singing models are detected, returns available models and
            tracks so you can prompt the user for assignments.
        show_name: Which show folder to generate the sequence in (e.g., "christmas",
            "halloween"). If omitted and multiple shows exist, returns available
            shows so you can ask the user which one to use.
    """
    from xlights_mcp.sequencer.engine import generate_sequence

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    if mode not in ("auto", "guided", "template"):
        return {"error": f"Invalid mode '{mode}'. Use: auto, guided, template"}

    config = get_config()
    show_path = _resolve_show(config, show_name)
    if isinstance(show_path, dict):
        return show_path

    result = generate_sequence(
        mp3_path=path,
        show_path=show_path,
        mode=mode,
        palette_hint=palette_hint,
        theme=theme,
        audio_config=config.audio,
        vocal_assignments=vocal_assignments,
    )
    return result


@mcp.tool()
def preview_plan(mp3_path: str, mode: str = "auto", show_name: str | None = None) -> dict:
    """Preview the sequence generation plan without creating a file.

    Shows what effects would be placed on which models, based on the
    audio analysis and selected mode.

    Args:
        mp3_path: Path to the .mp3 file
        mode: Generation mode — "auto", "guided", or "template"
        show_name: Which show folder to preview against. If omitted and multiple
            shows exist, returns available shows so you can ask the user.
    """
    from xlights_mcp.sequencer.engine import preview_sequence_plan

    path = Path(mp3_path).expanduser()
    if not path.exists():
        return {"error": f"File not found: {path}"}

    config = get_config()
    show_path = _resolve_show(config, show_name)
    if isinstance(show_path, dict):
        return show_path

    return preview_sequence_plan(
        mp3_path=path,
        show_path=show_path,
        mode=mode,
        audio_config=config.audio,
    )


# ---------------------------------------------------------------------------
# Sequence Remapping Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def remap_sequence(
    import_path: str,
    overrides: dict[str, str] | None = None,
    pixel_threshold: float = 0.70,
    show_name: str | None = None,
) -> dict:
    """Import a sequence from a different show layout and remap it to your models.

    Accepts a .xsq file or .zip package from the xLights community. Automatically
    matches imported models to your show's models using name similarity, model type,
    and pixel count. Generates a new .xsq with effects remapped to your layout.

    Args:
        import_path: Path to the .xsq or .zip file to import.
        overrides: Optional dict mapping imported model names to your model names.
            These take precedence over automatic matching.
        pixel_threshold: Similarity threshold for pixel count matching (0.0-1.0).
            Default 0.70 means models must have at least 70% pixel count similarity.
        show_name: Which show folder to import into (e.g., "christmas", "halloween").
            If omitted and multiple shows exist, returns available shows so you can
            ask the user which one to use.

    Returns:
        Dict with mapping report, output path, and summary statistics.
    """
    from xlights_mcp.remapper.importer import import_package
    from xlights_mcp.remapper.matcher import (
        build_candidates_from_import,
        build_candidates_from_user_show,
        match_models,
    )
    from xlights_mcp.remapper.generator import generate_remapped_sequence
    from xlights_mcp.remapper.models import RemapResult
    from xlights_mcp.xlights.show import load_show_config

    import_file = Path(import_path).expanduser()

    # Validate import file
    if not import_file.exists():
        return RemapResult(
            success=False, error=f"File not found: {import_file}"
        ).model_dump()

    ext = import_file.suffix.lower()
    if ext not in (".xsq", ".zip"):
        return RemapResult(
            success=False,
            error=f"Unsupported file type: {ext}. Use .xsq or .zip.",
        ).model_dump()

    # Resolve show folder
    config = get_config()
    show_result = _resolve_show(config, show_name)
    if isinstance(show_result, dict):
        return show_result
    show_path = show_result

    try:
        show_config = load_show_config(show_path)
    except Exception as e:
        return RemapResult(
            success=False, error=f"Failed to load show config: {e}"
        ).model_dump()

    if not show_config.models and not show_config.model_groups:
        return RemapResult(
            success=False, error="No models found in user's active show."
        ).model_dump()

    # Import the sequence
    try:
        seq_data, lxml_root, imported_meta, extracted_assets = import_package(
            import_file, show_path
        )
    except Exception as e:
        return RemapResult(
            success=False, error=str(e)
        ).model_dump()

    if not seq_data.model_names:
        return RemapResult(
            success=False, error="Imported sequence contains no models with effects."
        ).model_dump()

    # Build candidates
    user_candidates = build_candidates_from_user_show(
        show_config.models, show_config.model_groups
    )
    imported_candidates = build_candidates_from_import(
        seq_data.model_names, imported_meta, seq_data.model_effect_counts
    )

    # Run matching
    report = match_models(
        imported_candidates=imported_candidates,
        user_candidates=user_candidates,
        threshold=pixel_threshold,
        overrides=overrides or {},
        imported_source=str(import_file),
        has_imported_metadata=imported_meta is not None,
        timing_tracks_preserved=len(seq_data.timing_track_names),
        extracted_assets=extracted_assets,
    )

    # Generate remapped .xsq
    try:
        output_path, missing_assets, asset_warnings = generate_remapped_sequence(
            root=lxml_root,
            report=report,
            show_folder=show_path,
            fallback_name=import_file.stem,
        )
    except Exception as e:
        return RemapResult(
            success=False, error=f"Failed to generate remapped sequence: {e}"
        ).model_dump()

    # Enrich report with post-generation info
    report.missing_assets = missing_assets
    report.warnings.extend(asset_warnings)

    return RemapResult(
        success=True,
        output_path=str(output_path),
        mapping_report=report,
    ).model_dump()


# ---------------------------------------------------------------------------
# FPP Integration Tools
# ---------------------------------------------------------------------------


@mcp.tool()
def fpp_status() -> dict:
    """Check Falcon Pi Player connection status and current state.

    Returns FPP version, current playlist, scheduler state, etc.
    """
    from xlights_mcp.fpp.client import get_fpp_status

    config = get_config()
    return get_fpp_status(config.fpp)


@mcp.tool()
def fpp_upload_sequence(fseq_path: str, audio_path: str | None = None) -> dict:
    """Upload a sequence (.fseq) and optional audio to Falcon Pi Player.

    Args:
        fseq_path: Path to the .fseq file to upload
        audio_path: Optional path to the audio file (.mp3/.ogg)
    """
    from xlights_mcp.fpp.upload import upload_sequence

    config = get_config()
    return upload_sequence(config.fpp, Path(fseq_path), Path(audio_path) if audio_path else None)


@mcp.tool()
def fpp_list_playlists() -> dict:
    """List all playlists on the Falcon Pi Player."""
    from xlights_mcp.fpp.client import list_playlists

    config = get_config()
    return list_playlists(config.fpp)


@mcp.tool()
def fpp_start_playlist(playlist_name: str, repeat: bool = False) -> dict:
    """Start a playlist on the Falcon Pi Player.

    Args:
        playlist_name: Name of the playlist to start
        repeat: Whether to loop the playlist
    """
    from xlights_mcp.fpp.client import start_playlist

    config = get_config()
    return start_playlist(config.fpp, playlist_name, repeat)


@mcp.tool()
def fpp_stop() -> dict:
    """Stop current playback on the Falcon Pi Player."""
    from xlights_mcp.fpp.client import stop_playback

    config = get_config()
    return stop_playback(config.fpp)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    """Run the xLights MCP server."""
    logging.basicConfig(level=logging.INFO)
    logger.info("Starting xLights MCP Server v0.1.0")

    # Ensure config is loaded at startup
    config = get_config()
    logger.info(f"Active show: {config.active_show}")
    logger.info(f"Show path: {config.active_show_path}")

    if sys.platform == "win32":
        from xlights_mcp import win_stdio

        if win_stdio.stdin_is_pipe():
            win_stdio.run(mcp)
            return

    mcp.run()


if __name__ == "__main__":
    main()
