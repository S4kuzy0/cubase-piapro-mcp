"""Regression checks for a sparse beat grid and overlapping drum hits."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import mido
import numpy as np

from score import Note, RATE, Transcriber, tempo, write_midi


class ScoreTests(unittest.TestCase):
    def test_tempo_with_a_missing_kick_and_short_fill(self):
        times = [beat * 60 / 138 for beat in range(31) if beat != 6]
        times.append(times[-1] + 0.15)
        kicks = [Note(t, t + 0.05, 36, 100) for t in times]
        self.assertEqual(tempo(kicks), (138.0, "kick intervals"))

    def test_overlapping_hits_keep_two_onsets_and_releases(self):
        hits = [Note(0, 0.07, 42, 100), Note(0.05, 0.12, 42, 80)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hats.mid"
            write_midi(path, {"Hats": hits}, 120, 0.5)
            track = mido.MidiFile(path).tracks[1]
        position = 0
        events = []
        for msg in track:
            position += msg.time
            if msg.type in ("note_on", "note_off"):
                events.append((position, msg.type, msg.note, msg.velocity))
        self.assertEqual(events, [(0, "note_on", 42, 100), (48, "note_on", 42, 80),
                                  (67, "note_off", 42, 0), (115, "note_off", 42, 0)])

    @unittest.skipUnless(os.environ.get("WAV_REBUILD_CONFIG"), "Local pitch model required")
    def test_lead_transcription_preserves_pitch_and_rests(self):
        config = json.loads(Path(os.environ["WAV_REBUILD_CONFIG"]).read_text(encoding="utf-8-sig"))
        audio = np.zeros(RATE * 3, dtype=np.float32)
        for start, frequency in [(0.2, 440.0), (1.8, 523.25)]:
            t = np.arange(RATE // 2) / RATE
            tone = np.sin(2 * np.pi * frequency * t) * np.hanning(len(t))
            offset = round(start * RATE)
            audio[offset:offset + len(t)] = tone
        notes = Transcriber(config["pitch_model"]).notes(audio, "Lead")
        for start, key in [(0.2, 69), (1.8, 72)]:
            self.assertTrue(any(n.key == key and abs(n.start - start) < .17 for n in notes), notes)


if __name__ == "__main__":
    unittest.main()
