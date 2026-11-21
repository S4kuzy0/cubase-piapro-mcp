import pytest

from cubase_mcp import live_midi
from cubase_mcp.errors import IntegrationError
from piapro_mcp import windows


def test_editor_identity_excludes_the_cubase_plugin_wrapper(monkeypatch):
    native = {"handle": 1, "visible": True, "class": "Afx:native", "title": "Piapro Studio"}
    wrapper = {"handle": 2, "visible": True, "class": "SteinbergWindowClass", "title": "01 - Piapro Studio VSTi"}
    monkeypatch.setattr(windows, "windows", lambda: [native, wrapper])
    assert windows.piapro_root() == native
    monkeypatch.setattr(windows, "windows", lambda: [wrapper])
    with pytest.raises(IntegrationError, match="PIAPRO_NOT_UNIQUE"):
        windows.piapro_root()
    monkeypatch.setattr(windows, "windows", lambda: [native, native | {"handle": 3}])
    with pytest.raises(IntegrationError, match="PIAPRO_NOT_UNIQUE"):
        windows.piapro_root()


def test_native_file_command_uses_shared_transport_guard(monkeypatch):
    monkeypatch.setattr(windows, "api", lambda: (None, None, None))
    monkeypatch.setattr(windows, "piapro_root", lambda: {"handle": 1})
    monkeypatch.setattr(live_midi, "get_state", lambda: {
        "connected": True, "state": {"playing": 1, "recording": 0},
    })
    with pytest.raises(IntegrationError, match="TRANSPORT_RUNNING"):
        windows._send_file("export_vsqx", "test.vsqx", 1)
