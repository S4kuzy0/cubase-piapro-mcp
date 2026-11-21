"""Local stdio tools. Logs go to stderr."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict

from cubase_mcp import live_midi, storage
from cubase_mcp.errors import IntegrationError

from . import __version__, expression_ranges, expressions, host, note_selection
from . import piapro_evec, projects, singers, windows

mcp = MCPServer(
    "piapro",
    instructions=(
        "Piapro Studio vocal score tools for VSQX and legacy binary PPSF. "
        "Inspect files before edits and use the source SHA-256. Snapshot and verify live edits. "
        "Piapro supports one plugin instance per computer. Reuse it when present. "
        "Note IDs and score track indices are internal to Piapro."
    ),
)
READ = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
WRITE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)


class NoteChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    start_tick: int | None = None
    duration_tick: int | None = None
    note_num: int | None = None
    velocity: int | None = None
    lyric: str | None = None
    phoneme: str | None = None


class CurvePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tick: int
    value: int


class NewNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_tick: int
    duration_tick: int
    note_num: int
    velocity: int = 64
    lyric: str = "あ"
    phoneme: str = "a"


class ExpressionStyle(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    bend_depth: int | None = None
    bend_length: int | None = None
    decay: int | None = None
    accent: int | None = None
    opening: int | None = None
    velocity: int | None = None
    rise_portamento: bool | None = None
    fall_portamento: bool | None = None


class VibratoPoint(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    position: float
    value: int


class VibratoExpression(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    length_percent: float | None = None
    depth_curve: list[VibratoPoint] | None = None
    rate_curve: list[VibratoPoint] | None = None


class ExpressionSettings(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    style: ExpressionStyle | None = None
    vibrato: VibratoExpression | None = None
    evec_color: str | None = None
    evec_release: str | None = None
    evec_pronunciation: str | None = None
    evec_consonant_repeat: int | None = None


class NoteExpressionChange(ExpressionSettings):
    id: str


class NoteRange(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    track_index: int
    part_index: int
    start_note_index: int = 0
    end_note_index: int | None = None


class NoteSelection(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    note_ids: list[str] | None = None
    ranges: list[NoteRange] | None = None


@mcp.tool(annotations=READ)
def get_capabilities() -> dict:
    """Report the Piapro score and native editor support."""
    return {
        "version": __version__,
        "transport": "stdio",
        "file_editing": ["vsqx3", "vsqx4", "legacy-ppsf-notes-singers-expressions-evec"],
        "native_exports": ["vsqx", "ppsf", "wav"],
        "live_loading": "reuse the single Piapro instance; first load uses the validated Cubase 14 English selector",
        "miku_pronunciation_inventory": sorted(
            expressions.PRONUNCIATION_CONSONANTS | expressions.PRONUNCIATION_SINGLE_PHONEMES
        ),
        "state_dir": str(storage.state_dir()),
    }


@mcp.tool(annotations=READ)
def inspect_project(
    path: str, include_notes: bool = False, offset: int = 0, limit: int = 200
) -> dict:
    """Read a VSQX or legacy PPSF score. Returns current SHA-256; note pages have stable IDs for this hash."""
    return projects.inspect_project(path, include_notes, offset, limit)


@mcp.tool(annotations=WRITE)
def edit_notes(
    path: str, output_path: str, changes: list[NoteChange], expected_sha256: str
) -> dict:
    """Edit specified existing notes directly. Same-path overwrite requires the inspected hash and creates a durable backup. Other outputs must be new."""
    return projects.edit_notes(
        path,
        output_path,
        [change.model_dump(exclude_none=True) for change in changes],
        expected_sha256,
    )


@mcp.tool(annotations=WRITE)
def transpose_notes(
    path: str,
    output_path: str,
    semitones: int,
    expected_sha256: str,
    track_index: int | None = None,
) -> dict:
    """Transpose existing notes in a file or one track, preserving all unrelated data; live editor is not changed."""
    return projects.transpose(
        path, output_path, semitones, expected_sha256, track_index
    )


@mcp.tool(annotations=READ)
def list_recovery_copies(original_path: str | None = None) -> dict:
    """List up to 100 recorded recovery copies, optionally for an exact original path."""
    return {"backups": [item for item in storage.list_backups(original_path)
                        if Path(item["original_path"]).suffix.lower() in ('.vsqx', '.ppsf')]}


@mcp.tool(annotations=WRITE)
def restore_recovery_copy(
    backup_path: str, target_path: str, expected_current_sha256: str
) -> dict:
    """Restore a recorded backup to its original target, after checking current hash and backing up the current version."""
    if Path(target_path).suffix.lower() not in ('.vsqx', '.ppsf'):
        raise IntegrationError("UNSUPPORTED_FORMAT", "Use the MCP that owns this file format.")
    return storage.restore_backup(backup_path, target_path, expected_current_sha256)


@mcp.tool(annotations=READ)
def daw_get_status() -> dict:
    """Read the Piapro editor windows and shared MIDI status; no focus, clicks or mutations."""
    return {
        "windows": [window for window in windows.windows()
                    if "piapro studio" in window["title"].lower()] if os.name == "nt" else [],
        "midi": live_midi.get_state(),
    }


@mcp.tool(annotations=WRITE)
def set_control_curve(
    path: str,
    output_path: str,
    expected_sha256: str,
    track_index: int,
    part_index: int,
    controller: str,
    points: list[CurvePoint],
    mode: str = "replace",
) -> dict:
    """Replace/merge one VSQX controller curve. PIT uses -8192..8191; PBS 0..24; other controllers 0..127. Ticks are part-relative."""
    return projects.set_curve(
        path,
        output_path,
        expected_sha256,
        track_index,
        part_index,
        controller,
        [point.model_dump() for point in points],
        mode,
    )


@mcp.tool(annotations=READ)
def read_control_curve(
    path: str,
    track_index: int,
    part_index: int,
    controller: str,
    offset: int = 0,
    limit: int = 500,
) -> dict:
    """Read one VSQX controller curve as part-relative tick/value points, with source SHA-256 and pagination."""
    from . import vsqx
    from .errors import IntegrationError

    source, data, sha = storage.read_file(path)
    if source.suffix.lower() != ".vsqx" or offset < 0 or not 1 <= limit <= 2000:
        raise IntegrationError(
            "INVALID_CURVE_REQUEST",
            "Use a VSQX file, nonnegative offset, and limit from 1 to 2000.",
        )
    points = vsqx.read_curve(data, track_index, part_index, controller)
    return {
        "sha256": sha,
        "controller": controller,
        "point_count": len(points),
        "points": points[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(points) else None,
    }


@mcp.tool(annotations=WRITE)
def set_vsqx_singer(
    path: str,
    output_path: str,
    expected_sha256: str,
    track_index: int,
    part_index: int,
    voice_bank: int,
    voice_program: int,
) -> dict:
    """Set all singer events in one VSQX part to an existing voice-table entry. Does not install voicebanks or change the live editor."""
    from . import vsqx
    from .errors import IntegrationError

    source, data, _ = projects.read_expected(path, expected_sha256)
    if source.suffix.lower() != ".vsqx" or Path(output_path).suffix.lower() != ".vsqx":
        raise IntegrationError(
            "FORMAT_MISMATCH", "Singer changes currently require VSQX."
        )
    result = vsqx.set_singer(data, track_index, part_index, voice_bank, voice_program)
    return storage.write_result(source, output_path, result, expected_sha256) | {
        "live_state_updated": False
    }


@mcp.tool(annotations=WRITE)
def arrange_vsqx_notes(
    path: str,
    output_path: str,
    expected_sha256: str,
    additions: list[NewNote] | None = None,
    deletions: list[str] | None = None,
    track_index: int = 0,
    part_index: int = 0,
) -> dict:
    """Insert/delete VSQX notes directly. Additions inherit the first remaining note's style. IDs of deletions refer to the inspected input; additions use part-relative ticks."""
    return projects.arrange_notes(
        path,
        output_path,
        expected_sha256,
        [note.model_dump() for note in additions] if additions else None,
        deletions,
        track_index,
        part_index,
    )


@mcp.tool(annotations=WRITE)
def create_vsqx(
    voice_source_path: str,
    output_path: str,
    notes: list[NewNote],
    voice_bank: int = 0,
    voice_program: int = 0,
    tempo_bpm: float = 120.0,
    track_name: str = "Vocal",
) -> dict:
    """Create a new VSQX4 score using only the voice table from a local VSQX4. No music is copied. Select an existing voice bank/program; ticks are relative to the new part."""
    return projects.create_score(
        voice_source_path,
        output_path,
        [note.model_dump() for note in notes],
        voice_bank,
        voice_program,
        tempo_bpm,
        track_name,
    )


@mcp.tool(annotations=READ)
def piapro_list_menus() -> dict:
    """Read the actual open Piapro editor's menu names and enabled states; no hard-coded handles."""
    return {"menus": windows.list_menus()}


@mcp.tool(annotations=WRITE)
def piapro_export(kind: str, output_path: str, timeout_seconds: int = 30) -> dict:
    """Export current Piapro state as vsqx/ppsf/wav through native menu/dialog commands. WAV in VSTi exports the selected Piapro track. Output must be new. Optional title-bar focus fallback only; file is validated before success."""
    return windows.export_file(kind, output_path, timeout_seconds)


@mcp.tool(annotations=WRITE)
def piapro_import(
    path: str, expected_sha256: str, initialize_empty: bool = False
) -> dict:
    """Import an immutable score copy after exporting a native recovery snapshot. Export/readback is required. VSQX/MIDI may append tracks. initialize_empty permits a first import only when empty-menu state and stopped MIDI host feedback agree."""
    return windows.import_file(path, expected_sha256, allow_empty=initialize_empty)


@mcp.tool(annotations=WRITE)
def piapro_list_singers(path: str | None = None) -> dict:
    """List native singer fingerprints, Piapro INTERNAL track assignments and captured local profiles. With path, inspect/capture a legacy PPSF without UI. Without path, export the actual stopped live editor and return its revision. Installed metadata does not prove activation. Definitions contain settings, never voicebank audio."""
    return singers.list_from_file(path) if path is not None else singers.list_live()


@mcp.tool(annotations=WRITE)
def set_ppsf_singer(path: str, output_path: str, expected_sha256: str,
                    track_index: int, singer_id: str) -> dict:
    """Assign a captured native singer to ONE internal PPSF track, retaining all music and unrelated settings. Requires current file SHA-256 and singer ID from piapro_list_singers. No live update. Unknown/timed/shared program layouts are refused; same-path overwrite has a verified backup."""
    return singers.set_file(path, output_path, expected_sha256, track_index, singer_id)


@mcp.tool(annotations=WRITE)
def piapro_set_singer(track_index: int, singer_id: str, expected_revision: str) -> dict:
    """Change ONE Piapro INTERNAL track singer using a captured native definition. Use latest piapro_list_singers revision, not a Cubase UID/revision. Requires stopped host feedback; snapshots before change, imports native PPSF, verifies all track assignments and unrelated song/plugin data, attempts verified recovery on failure. Changes remain unsaved in Cubase; phonemes/lyrics stay unchanged."""
    return singers.set_live(track_index, singer_id, expected_revision)


@mcp.tool(annotations=WRITE)
def piapro_read_note_expression(path: str | None = None, offset: int = 0, limit: int = 100,
                                selection: NoteSelection | None = None) -> dict:
    """Read logical native PPSF note style, vibrato curves and EVEC assignments. With path, file-only; otherwise export actual stopped Piapro and return an expression revision. IDs t#:p#:n# belong to this snapshot, not physical e# events or Cubase UIDs. Vibrato curve positions span zero to one and values zero to 127. Returns a bounded page."""
    if offset < 0 or not 1 <= limit <= 1000:
        raise expressions.IntegrationError('INVALID_PAGINATION', 'Use a nonnegative offset and a limit from one to 1000.')
    result = expressions.read_native_file(path) if path is not None else expressions.list_live()
    if selection is not None:
        result = note_selection.filter_info(result, selection.model_dump(exclude_none=True))
    result['note_count'] = len(result['notes'])
    result['notes'] = result['notes'][offset:offset + limit]
    return result | {'offset': offset, 'limit': limit}


@mcp.tool(annotations=WRITE)
def edit_ppsf_note_expression(path: str, output_path: str, expected_sha256: str,
                              changes: list[NoteExpressionChange]) -> dict:
    """File-only native PPSF expression edits with exact source SHA-256. Styles: bend depth/length, decay, accent (0..100), opening/velocity (0..127), boolean portamento. Normal/Type1 vibrato supports length percent and depth/rate curves. Miku EVEC pronunciation none/mild/strong and repeat 1..4 support verified Japanese vowels/nasal and 29 consonants with a Japanese vowel; use get_capabilities for inventory. Existing compiled color soft/power and release short/long may switch; first enable/disable needs host generation. Unknown associations/profiles are refused. No live update."""
    return expressions.set_file(path, output_path, expected_sha256,
                                [c.model_dump(exclude_none=True) for c in changes])


@mcp.tool(annotations=WRITE)
def piapro_set_note_expression(changes: list[NoteExpressionChange], expected_revision: str) -> dict:
    """Apply native note expressions using the latest piapro_read_note_expression revision and logical IDs. No content clicks. Saves a real snapshot, imports a validated native edit, verifies complete musical/expression data and attempts verified recovery on failure. Native vibrato currently supports the captured Normal/Type1 profile. Changes remain unsaved in Cubase."""
    return expressions.set_live([c.model_dump(exclude_none=True) for c in changes], expected_revision)


@mcp.tool(annotations=WRITE)
def edit_ppsf_note_expression_range(path: str, output_path: str, expected_sha256: str,
                                    selection: NoteSelection, settings: ExpressionSettings) -> dict:
    """Apply uniform native settings to explicit logical IDs OR multiple internal track/part note-index ranges. Indexes are zero-based; end_note_index is exclusive, omitted end means the part end. Overlaps are deduplicated; missing/empty ranges are rejected. Full file SHA required. Styles, Normal/Type1 vibrato, verified Miku pronunciation/repeat and already compiled EVEC switches use native data. First color/release generation or disable requires the live range tool. Does not update the live editor."""
    return expression_ranges.set_file(path, output_path, expected_sha256,
        selection.model_dump(exclude_none=True), settings.model_dump(exclude_none=True))


@mcp.tool(annotations=WRITE)
def piapro_set_note_expression_range(selection: NoteSelection, settings: ExpressionSettings,
                                     expected_revision: str, allow_dialog_fallback: bool = False) -> dict:
    """Apply uniform settings only to explicit logical IDs OR multiple zero-based half-open part note-index ranges. Uses the latest whole-song expression revision. Native edits are preferred. Explicit fallback enables first Miku EVEC color/release generation or disable on disposable internal work tracks in the SAME Piapro instance, verifies singer/notes/active state, merges only targets and removes temporary content. No need to open/select user parts. Up to 4096 notes/256 ranges/16 groups; unknown phonemes/references/layouts refused. Release-only host generation with varying vibrato is refused because Piapro drops tail curve points; keep color, disable both or explicitly request constant curves. Full native readback/recovery; Cubase remains unsaved."""
    return expression_ranges.set_live(selection.model_dump(exclude_none=True),
        settings.model_dump(exclude_none=True), expected_revision, allow_dialog_fallback)


@mcp.tool(annotations=WRITE)
def piapro_set_part_evec(track_index: int, part_index: int, expected_revision: str,
                         color: str | None = None, release: str | None = None,
                         allow_dialog_fallback: bool = False) -> dict:
    """Generate/disable Miku EVEC through the bounded Piapro settings fallback. Scope: ALL notes of the requested CURRENTLY OPEN piano-roll part on the active SINGLE-PART track. Open that part first. Color none/soft/power; release none/short/long. Requires explicit fallback opt-in and latest expression revision. Verifies actual caption count, selected choices, native associations and all unrelated music; snapshots and verifies recovery. Existing compiled soft/power changes should prefer piapro_set_note_expression."""
    return piapro_evec.set_part(track_index, part_index, expected_revision, color, release, allow_dialog_fallback)


@mcp.tool(annotations=WRITE)
def cubase_load_piapro(
    expected_revision: str, track_name: str = "Piapro",
    allow_dialog_fallback: bool = False,
) -> dict:
    """Reuse/select/open the single existing Piapro instance and verify its native editor/menus. If absent, add the FIRST Piapro instrument track; this requires explicit allow_dialog_fallback. Never replaces an existing instrument. Piapro's one-instance-per-computer limit also includes other DAWs."""
    return host.load_piapro(expected_revision, track_name, allow_dialog_fallback)


def main():
    logging.basicConfig(level=logging.WARNING)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
