import os
import tempfile
import unittest
import wave

from jazz_retico.midi_export import export_session_midi, export_session_wav
from jazz_retico.music import LeadSheet
from jazz_retico.session import JamSession


class TestMidiAndWavExport(unittest.TestCase):
    def test_exports_valid_multitrack_midi_and_wav_from_committed_ius(self):
        session = JamSession(lead_sheet=LeadSheet.blues_in_bb(), bpm=140.0, seed=12)
        session.run_bars(bars=4)

        with tempfile.TemporaryDirectory() as tmpdir:
            midi_path = os.path.join(tmpdir, "jam.mid")
            wav_path = os.path.join(tmpdir, "jam.wav")

            export_session_midi(session.recorder, midi_path, bpm=140.0)
            export_session_wav(session.recorder, wav_path, bpm=140.0, sample_rate=11025)

            # Verify Standard MIDI Format 1 header and 4 tracks (Bass, Soloist, Comping, Drums)
            with open(midi_path, "rb") as f:
                data = f.read()
            self.assertTrue(data.startswith(b"MThd"))
            self.assertEqual(data.count(b"MTrk"), 4)
            self.assertGreater(len(data), 120)

            # Verify valid WAV file with non-zero audio energy
            with wave.open(wav_path, "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 11025)
                frames = wf.readframes(wf.getnframes())
            self.assertGreater(len(frames), 10000)
            self.assertTrue(any(b != 0 for b in frames))


if __name__ == "__main__":
    unittest.main()
