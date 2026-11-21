"""Host-side loading and verification for the single Piapro instrument."""

import re
import time

from cubase_mcp import live_midi
from cubase_mcp.cubase import _idle, add_track, project_root
from cubase_mcp.errors import IntegrationError
from cubase_mcp.storage import file_lock, state_dir

from . import windows


def load_piapro(expected_revision: str, track_name="Piapro", allow_dialog_fallback=False):
    snapshot = live_midi.list_tracks()
    if snapshot["revision"] != expected_revision:
        raise IntegrationError("TRACK_LIST_CHANGED", "List live tracks again before loading Piapro.")
    candidates = [track for track in snapshot["tracks"]
                  if track.get("kind") == "instrument" and "piapro" in track["plugin"].lower()]
    if not candidates and any("piapro" in track["plugin"].lower() for track in snapshot["tracks"]):
        raise IntegrationError("PIAPRO_OWNER_UNRESOLVED", "A channel references Piapro but no instrument-owner UID was identified. Inspect the routing before adding an instance.")
    if len(candidates) > 1:
        raise IntegrationError("PIAPRO_MULTIPLE_INSTANCES", "Multiple Piapro tracks exist. Resolve E10 before using this adapter.")
    added = None
    if not candidates:
        added = add_track("piapro", track_name, expected_revision, allow_dialog_fallback)
        snapshot = live_midi.list_tracks()
        candidates = [track for track in snapshot["tracks"] if track["id"] == added["track"]["id"]]
    track = candidates[0]
    with file_lock(state_dir() / "live-daw"):
        root = project_root()
        _idle(root)
        selection = live_midi.select_track(track["id"], snapshot["revision"])
        editors = [window for window in windows.windows() if window["pid"] == root["pid"]
                   and window["visible"] and window["class"].startswith("Afx:")
                   and "piapro studio" in window["title"].lower()]
        if not editors:
            live_midi.open_instrument_editor(track["id"], snapshot["revision"])
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                editor = windows.piapro_root()
                menus = windows.list_menus()
                if editor["pid"] == root["pid"] and any(re.search(r"导出|export|書き出し", menu["path"], re.I) for menu in menus):
                    return {"verified": True, "reused_existing_instance": added is None,
                            "track": track, "selection": selection, "editor": editor,
                            "editor_verified_by": "unique native Piapro editor and actual export menus",
                            "addition": added}
            except IntegrationError as exc:
                if exc.code != "PIAPRO_NOT_UNIQUE":
                    raise
            time.sleep(.1)
        raise IntegrationError("PIAPRO_EDITOR_UNVERIFIED", "Piapro host identity was found, but no unique usable native editor was verified.")
