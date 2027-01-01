"""Fail-closed transport gate: no real DAW, MIDI, file exports or imports."""
import unittest
from unittest.mock import patch, MagicMock
from cubase_mcp.errors import IntegrationError
from piapro_mcp import windows


class TransportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.gui = MagicMock()
        self.gui.PostMessage.side_effect = AssertionError("mocked dispatch boundary")
        self.host = MagicMock()
        mocks = {
            "api": MagicMock(return_value=(None, self.gui, None)),
            "piapro_root": MagicMock(return_value={"handle":1,"pid":2}),
            "dialogs": MagicMock(return_value=[]),
            "choose_command": MagicMock(return_value={"window":1,"command":2,"path":"mock"}),
            "activate_editor": MagicMock(return_value="mock"),
        }
        for attr, value in mocks.items():
            p = patch.object(windows, attr, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(windows.live_midi,"get_state",self.host)
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def host_state(playing=0., recording=0.):
        return {"connected": True, "state": {"playing": playing, "recording": recording}}

    def try_dispatch(self):
        windows._send_file("mock", "dummy.invalid", 0)

    def test_unverified_never_reaches_menu(self):
        invalid = [None, {}, {"connected": False}, {"connected": True},
                   {"connected": True, "state": {}},
                   self.host_state(None), self.host_state(recording=None),
                   self.host_state(float("nan")), self.host_state(float("inf")),
                   self.host_state(-1), self.host_state("0"), self.host_state(0.5)]
        for value in invalid:
            self.gui.reset_mock()
            windows.choose_command.reset_mock()
            self.host.return_value = value
            with self.subTest(value=value):
                with self.assertRaisesRegex(IntegrationError,"TRANSPORT_UNVERIFIED"):
                    self.try_dispatch()
                self.gui.PostMessage.assert_not_called()
                windows.choose_command.assert_not_called()

    def test_running_never_dispatches(self):
        for playing, recording in [(1,0),(0,1),(1,1)]:
            self.host.return_value = self.host_state(playing,recording)
            with self.subTest(playing=playing,recording=recording):
                with self.assertRaisesRegex(IntegrationError,"TRANSPORT_RUNNING"):
                    self.try_dispatch()
                self.gui.PostMessage.assert_not_called()

    def test_transport_changes_between_selection_and_dispatch(self):
        for later, reason in ((self.host_state(1,0),"TRANSPORT_RUNNING"),
                              ({"connected": False},"TRANSPORT_UNVERIFIED")):
            self.gui.reset_mock()
            self.host.side_effect = [self.host_state(),later]
            with self.subTest(later=later):
                with self.assertRaisesRegex(IntegrationError,reason):
                    self.try_dispatch()
                self.gui.PostMessage.assert_not_called()

    def test_verified_idle_reaches_only_mocked_dispatch_boundary(self):
        self.host.return_value = self.host_state()
        with self.assertRaisesRegex(AssertionError, "mocked dispatch boundary"):
            self.try_dispatch()
        self.assertEqual(self.host.call_count,2)
        self.gui.PostMessage.assert_called_once()
