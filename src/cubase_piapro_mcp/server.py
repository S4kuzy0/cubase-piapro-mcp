"""Local stdio MCP server. All logging stays off stdout."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict

from . import __version__, projects, storage, live_midi, windows, cubase, project_templates, singers, routing, expressions, piapro_evec, expression_ranges, note_selection
from . import audio_templates, cpr_midi, midiloop, vst_catalog

mcp = MCPServer(
    "cubase-piapro",
    instructions=(
        "Data-first Cubase/Piapro tools. Inspect files first and use their SHA-256 for writes. "
        "Prefer native PPSF/VSQX/MIDI file edits over UI operations. File edits do not update the live editor. "
        "CPR inspection is partial and read-only; its indexes are not live track IDs. "
        "Import makes a snapshot first, then requires export/readback verification. "
        "Live mixer controls apply only to the selected Cubase channel. "
        "List live tracks to obtain real host IDs and the current revision before track operations. "
        "Create projects from local standalone templates; never close an existing project implicitly. "
        "For supported audio templates, inspect the CPR and WAVs before creating a separate file-only project. "
        "Piapro supports only one instance per computer: reuse the existing instance. "
        "Piapro singer track_index is an INTERNAL score track, separate from Cubase host UIDs. "
        "Routing uses an explicitly enabled bounded UI fallback and actual readback; reserved MCP ports cannot be music routes. "
        "Native note expression IDs are logical t#:p#:n# associations, distinct from physical PPSF e# IDs and Cubase UIDs. "
        "Prefer native expression writes. Range tools use explicit logical IDs or half-open part note-index ranges. "
        "First EVEC enable/disable uses explicitly opted-in temporary internal work tracks, merged and removed before full readback. "
        "Do not claim success when verified/connected is false or an error is returned."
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


class AudioReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    expected_sha256: str


class MidiNote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    start_tick: int
    duration_tick: int
    note_num: int
    velocity: int = 80


class MidiTrack(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    channel: int
    notes: list[MidiNote]
    program: int | None = None
    bank_msb: int | None = None
    bank_lsb: int | None = None


class MidiPlacedNote(MidiNote):
    track_index: int
    channel: int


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
    """List implemented operations and exact limitations without changing any app."""
    return {
        "version": __version__,
        "transport": "stdio",
        "file_editing": ["vsqx3", "vsqx4", "legacy-ppsf-notes-singers-expressions-evec", "standard-midi"],
        "curves": "VSQX PIT/PBS/DYN/BRE/BRI/CLE/GEN/OPE/POR",
        "cpr": "partial read-only",
        "native_ppsf_gate": "exact binary roundtrip and native tail preservation; notes change events/matching editor copies; singers change only the table and two verified program copies",
        "live_control": "selected channel and transport over MIDI Remote, only if live feedback is available",
        "live_tracks": "host-cache-1 handshake, protocol-3 cached host UIDs/names/types/plugin identity, selection, and single audio/MIDI/Piapro additions; first 64 supported mixer tracks",
        "project_creation": "byte-copy a registered local standalone CPR template into a new directory; open only when no project is already open",
        "piapro_loading": "reuse/select/open the single existing instance, or add its first instrument track",
        "piapro_ui": "native activation notices, dynamic Win32 menus and standard dialogs; no foreground or pointer input for file operations",
        "piapro_singers": "native PPSF table and synchronized program copies; cached actual singer definitions, optimistic live revision, snapshot/import/readback and recovery",
        "note_expression": "native PPSF bend/accent/decay/opening/velocity/portamento; Normal/Type1 vibrato duration/depth/rate envelopes; logical EVEC associations; Miku pronunciation/repeat and compiled soft/power, short/long switching",
        "evec_host_generation": "explicit bounded settings UI on verified disposable internal Miku work tracks; merge only selected notes across parts/tracks, remove work tracks, complete native readback/recovery",
        "evec_range_host_validation": "verified native multi-part ranges, mixed-setting work-track generation and both-off; actual registered SDK first/individual-off/both-off with constant vibrato; varying release-only vibrato refused",
        "expression_selection": "explicit logical note_ids or multiple zero-based part note-index ranges with exclusive end; max 4096 notes, 256 ranges, 16 host-generation groups",
        "miku_pronunciation_inventory": sorted(expressions.PRONUNCIATION_CONSONANTS | expressions.PRONUNCIATION_SINGLE_PHONEMES),
        "midi_routing": "Cubase 14 English Routing inspector; host UID authorization, local Windows OCR, verified menu/field readback; instrument MIDI input and MIDI-track input/output",
        "cubase_dialog_fallback": "explicit allow_dialog_fallback for validated Cubase 14 English instrument/input selectors: DPI-scaled dialog-relative pointer messages, native search edit and key messages",
        "focus_click_enabled": os.environ.get("CUBASE_PIAPRO_FOCUS_CLICK") == "1",
        "file_operations_require_foreground": False,
        "backups": True,
        "concurrency": "required source SHA-256 plus per-target cross-process locks",
        "limitations": [
            "No arbitrary native CPR writes",
            "No Piapro NT ZIP editing",
            "Note insertion/deletion requires VSQX",
            "No automatic claim of live state after a file edit",
            "Piapro cannot run multiple plugin instances on the same computer (E10)",
            "New project creation does not close an existing project; template plugins/voicebanks must already be installed",
            "Additions are live/unsaved; MIDI input selection has no independent host routing readback",
            "Routing is a UI fallback, not a native routing API; only recognized current routes are offered",
            "Dedicated MCP ports and unverified All MIDI Inputs are not selectable music routes",
            "Singer writes require exact native roundtrip, known static program layout and a captured local definition; no timed singer automation",
            "Piapro drops additional vibrato points inside release-only tails: work generation of release-only EVEC with varying envelopes is refused before mutation; keep color, disable both, or explicitly choose constant curves",
        ],
        "state_dir": str(storage.state_dir()),
    }


@mcp.tool(annotations=READ)
def inspect_project(
    path: str, include_notes: bool = False, offset: int = 0, limit: int = 200
) -> dict:
    """Read VSQX, legacy PPSF, MIDI or partial CPR. Returns current SHA-256; note pages have stable IDs for this hash."""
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


@mcp.tool(annotations=WRITE)
def create_midi(
    output_path: str, tracks: list[MidiTrack], tempo_bpm: float,
    numerator: int = 4, denominator: int = 4, ticks_per_beat: int = 480,
    length_ticks: int | None = None,
) -> dict:
    """Write a new Standard MIDI File type 1 with a conductor and named note tracks. Channels, program and optional bank bytes are zero-based. Program Change is MIDI data, independent of VST assignment. File-only."""
    return projects.create_midi(output_path, [track.model_dump() for track in tracks], tempo_bpm,
                                numerator, denominator, ticks_per_beat, length_ticks)


@mcp.tool(annotations=WRITE)
def arrange_midi_notes(
    path: str, output_path: str, expected_sha256: str,
    additions: list[MidiPlacedNote] | None = None, deletions: list[str] | None = None,
) -> dict:
    """Insert or delete notes in a Standard MIDI File. Use current file SHA-256 and inspected note IDs. Returns a saved file and per-track counts. File-only."""
    return projects.arrange_midi_notes(path, output_path, expected_sha256,
                                       [note.model_dump() for note in additions or []], deletions or [])


@mcp.tool(annotations=WRITE)
def set_midi_track_patch(
    path: str, output_path: str, expected_sha256: str, track_index: int, channel: int,
    program: int, bank_msb: int | None = None, bank_lsb: int | None = None,
) -> dict:
    """Set the initial Bank Select/Program Change on the specified SMF track and channel. Values and indexes are zero-based. Later Program Change events are preserved. This writes MIDI data only."""
    return projects.set_midi_track_patch(path, output_path, expected_sha256,
                                         track_index, channel, program, bank_msb, bank_lsb)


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
def list_recovery_copies(original_path: str | None = None) -> dict:
    """List up to 100 recorded recovery copies, optionally for an exact original path."""
    return {"backups": storage.list_backups(original_path)}


@mcp.tool(annotations=WRITE)
def restore_recovery_copy(
    backup_path: str, target_path: str, expected_current_sha256: str
) -> dict:
    """Restore a recorded backup to its original target, after checking current hash and backing up the current version."""
    return storage.restore_backup(backup_path, target_path, expected_current_sha256)


@mcp.tool(annotations=READ)
def daw_get_status() -> dict:
    """Read Cubase/Piapro windows and MIDI feedback status; no focus, clicks or mutations."""
    return {
        "windows": windows.windows() if os.name == "nt" else [],
        "midi": live_midi.get_state(),
    }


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
def cubase_get_midi_routing(track_id: str, expected_revision: str,
                            allow_dialog_fallback: bool = False) -> dict:
    """Select a fresh live host UID and read recognized MIDI routes through the Cubase 14 English Routing inspector. Explicit UI fallback required: local Windows OCR and bounded window-relative messages; no physical cursor. Requires stopped transport and an expanded supported inspector. Returns actual selected labels, route IDs, host_revision and routing revision. Instrument tracks expose input only; MIDI tracks expose both. This is UI readback, not a native routing API."""
    return routing.get_routing(track_id, expected_revision, allow_dialog_fallback)


@mcp.tool(annotations=WRITE)
def cubase_set_midi_routing(track_id: str, expected_revision: str, expected_routing_revision: str,
                            input_route_id: str | None = None, output_route_id: str | None = None,
                            allow_dialog_fallback: bool = False) -> dict:
    """Set current route IDs from cubase_get_midi_routing, with its host_revision and routing revision. Explicit bounded UI fallback required. Reopens menus to verify actual input/output and retains a recovery checkpoint. Reserved MCP ports and unverified All MIDI Inputs are blocked. MIDI output applies ONLY to MIDI tracks; never replaces an instrument slot. No automatic Cubase save. On failure inspect recovery status before retrying."""
    return routing.set_routing(track_id, expected_revision, expected_routing_revision,
                               input_route_id, output_route_id, allow_dialog_fallback)


@mcp.tool(annotations=WRITE)
def cubase_control(action: str, value: float | None = None) -> dict:
    """Control play/stop/record or selected channel volume/pan/mute/solo via MIDI Remote. Success requires host feedback. Record starts recording."""
    return live_midi.control(action, value)


@mcp.tool(annotations=READ)
def cubase_list_templates() -> dict:
    """List hash-verified local standalone CPR templates. Templates contain no bundled commercial plugins or voicebanks."""
    return project_templates.list_templates()


@mcp.tool(annotations=WRITE)
def cubase_create_project(
    template_id: str, project_directory: str, name: str | None = None,
    open_project: bool = True, timeout_seconds: int = 40,
) -> dict:
    """Create a native project by byte-copying a registered local template into a NEW absolute directory. Never replaces existing content or closes another project. Opening requires no currently open project. Check live_state_verified; startup/licensing may remain pending. Use cubase_load_piapro afterward to verify its editor."""
    return cubase.create_project(template_id, project_directory, name, open_project, timeout_seconds)


@mcp.tool(annotations=READ)
def cubase_inspect_audio_template(path: str) -> dict:
    """Read a supported Cubase 14 RIF2 template's WAV slots, track names, geometry, and source SHA-256. A PCM WAV path returns replacement format and SHA-256. The CPR must use one full-length WAV at frame zero per track, copied to its Audio folder."""
    return audio_templates.inspect(path)


@mcp.tool(annotations=READ)
def cubase_verify_midi_import(
    path: str, midi_path: str, expected_start_tick: int = 0, track_map: dict[str, str] | None = None,
) -> dict:
    """Compare SMF note tracks with single parts on MIDI or instrument tracks in a saved Cubase 14 RIF2 project, including notes from native MIDI Loops. Optionally map exact source names to destination names. Checks placement, timing, length, pitch, velocity and channel at 480 ticks per quarter. Reports part length separately. Read-only."""
    return cpr_midi.verify(path, midi_path, expected_start_tick, track_map)


@mcp.tool(annotations=READ)
def cubase_inspect_midi_loop(path: str) -> dict:
    """Read an exported Cubase 14 sfizz-multi instrument MIDI Loop's hash, part, tempo and SFZ path. File-only."""
    return midiloop.inspect(path)


@mcp.tool(annotations=WRITE)
def cubase_create_midi_loop(
    template_path: str, expected_template_sha256: str, midi_path: str,
    expected_midi_sha256: str, track_name: str, sfz_path: str, output_path: str,
) -> dict:
    """Create a new .midiloop from one named SMF note track, an existing SFZ, and a hash-checked native sfizz-multi loop. Keeps the template tempo and meter. Notes use whole ticks at 480 PPQ and the track ends on a quarter note. Copies note events only. Import into empty project space in Cubase to create the instrument track. No CPR writes, host actions, or playback verification."""
    return midiloop.create(template_path, expected_template_sha256, midi_path,
                           expected_midi_sha256, track_name, sfz_path, output_path)


@mcp.tool(annotations=READ)
def cubase_list_vst3_instruments() -> dict:
    """List instrument classes and class IDs from the configured Cubase LE VST3 scan cache. Scanned metadata does not establish current license, loaded state, or assignability."""
    return vst_catalog.list_instruments()


@mcp.tool(annotations=WRITE)
def cubase_create_audio_project(
    path: str, expected_sha256: str, project_directory: str,
    name: str | None = None, replacements: dict[str, AudioReplacement] | None = None,
) -> dict:
    """Create a separate native audio project with its own Audio folder. Use a new sibling directory with a name and CPR filename matching the template's UTF-8 byte widths. Key replacements by inspected slot filename and supply hash-checked PCM WAVs of the same format and frame count. File-only, with no Cubase launch or live playback verification."""
    return audio_templates.create(path, expected_sha256, project_directory, name, {
        slot: (item.path, item.expected_sha256) for slot, item in (replacements or {}).items()
    })


@mcp.tool(annotations=READ)
def cubase_list_tracks() -> dict:
    """Read actual live track IDs, names, plugin identities and selection via MIDI Remote. Returns the revision required by track writes. Scope: first 64 audio/instrument/sampler/MIDI channels, including hidden channels; excludes folders, inputs and outputs. CPR indexes cannot be substituted."""
    return live_midi.list_tracks()


@mcp.tool(annotations=WRITE)
def cubase_select_track(track_id: str, expected_revision: str) -> dict:
    """Select a live host ID from cubase_list_tracks. Reject a stale revision; requires repeated real selected-track feedback. No cursor operations."""
    with storage.file_lock(storage.state_dir() / "live-daw"):
        return live_midi.select_track(track_id, expected_revision)


@mcp.tool(annotations=WRITE)
def cubase_add_track(
    track_type: str, name: str, expected_revision: str,
    allow_dialog_fallback: bool = False,
) -> dict:
    """Add ONE audio, midi or piapro host track and verify its new UID/name. Requires fresh live revision and stopped transport. MIDI/Piapro require explicit allow_dialog_fallback for bounded Cubase 14 English dialog-relative selector messages; audio uses native edit/button messages. Existing Piapro is rejected to prevent E10. New tracks remain unsaved; checkpoint records original inventory/selection."""
    return cubase.add_track(track_type, name, expected_revision, allow_dialog_fallback)


@mcp.tool(annotations=WRITE)
def cubase_load_piapro(
    expected_revision: str, track_name: str = "Piapro",
    allow_dialog_fallback: bool = False,
) -> dict:
    """Reuse/select/open the single existing Piapro instance and verify its native editor/menus. If absent, add the FIRST Piapro instrument track; this requires explicit allow_dialog_fallback. Never replaces an existing instrument. Piapro's one-instance-per-computer limit also includes other DAWs."""
    return cubase.load_piapro(expected_revision, track_name, allow_dialog_fallback)


def main():
    logging.basicConfig(level=logging.WARNING)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
