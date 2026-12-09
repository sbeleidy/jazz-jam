import unittest

from jazz_retico.ius import (
    ApplauseIU,
    BassLineIU,
    CadenceCueIU,
    ChordVoicingIU,
    DriftWarningIU,
    NoteHypothesisIU,
    PhaseTickIU,
    VetoIU,
)
from jazz_retico.music import (
    ChordSymbol,
    LeadSheet,
    harmonic_consonance,
    is_guide_tone,
    midi_to_note_name,
    nearest_chord_tone,
)
from jazz_retico.retico_core_compat import AbstractModule, UpdateType


class _StubCreator(AbstractModule):
    @staticmethod
    def name():
        return "Stub"

    @staticmethod
    def description():
        return "Stub creator"

    @staticmethod
    def input_ius():
        return []

    @staticmethod
    def output_iu():
        return PhaseTickIU

    def process_update(self, update_message):
        return None


class TestMusicTheoryAndLeadSheet(unittest.TestCase):
    def test_chord_tones_and_guide_tones_for_dominant_seventh(self):
        # G7: G(7), B(11), D(2), F(5); guide tones are 3rd=B(11) and 7th=F(5)
        g7 = ChordSymbol.parse("G7")
        self.assertEqual(g7.root_pc, 7)
        self.assertEqual(g7.chord_pcs, (7, 11, 2, 5))
        self.assertEqual(g7.guide_tone_pcs, (11, 5))
        self.assertTrue(is_guide_tone(71, g7))  # B4
        self.assertTrue(is_guide_tone(65, g7))  # F4
        self.assertFalse(is_guide_tone(67, g7))  # G4 is root, not guide tone

    def test_twelve_bar_blues_lead_sheet_lookup(self):
        sheet = LeadSheet.blues_in_bb()
        self.assertEqual(sheet.bars, 12)
        self.assertEqual(sheet.chord_at(bar=0, beat=0).name, "Bb7")
        self.assertEqual(sheet.chord_at(bar=4, beat=0).name, "Eb7")
        self.assertEqual(sheet.chord_at(bar=8, beat=0).name, "Cm7")
        self.assertEqual(sheet.chord_at(bar=9, beat=0).name, "F7")
        # Wraps cleanly across choruses
        self.assertEqual(sheet.chord_at(bar=12, beat=0).name, "Bb7")

    def test_harmonic_consonance_ranks_guide_tones_above_avoid_notes(self):
        cmaj7 = ChordSymbol.parse("Cmaj7")
        # E4 (64) is major 3rd (guide tone); F#4 (66) is #11 tension; C#4 (61) is harsh b9 clash
        self.assertGreater(harmonic_consonance(64, cmaj7), harmonic_consonance(66, cmaj7))
        self.assertGreater(harmonic_consonance(66, cmaj7), harmonic_consonance(61, cmaj7))

    def test_nearest_chord_tone_resolves_chromatic_wrong_note_by_semitone(self):
        # Over Bb7 (Bb=10, D=2, F=5, Ab=8), E4 (64) is a semitone from F4 (65) or Eb4; nearest chord tone is F4 (65)
        bb7 = ChordSymbol.parse("Bb7")
        resolved = nearest_chord_tone(64, bb7)
        self.assertIn(resolved % 12, bb7.chord_pcs)
        self.assertLessEqual(abs(resolved - 64), 2)

    def test_midi_to_note_name(self):
        self.assertEqual(midi_to_note_name(60), "C4")
        self.assertEqual(midi_to_note_name(69), "A4")


class TestJazzIncrementalUnits(unittest.TestCase):
    def test_ius_preserve_provenance_and_role_fields(self):
        creator = _StubCreator()
        chord = ChordSymbol.parse("Dm7")
        tick = PhaseTickIU(
            creator=creator,
            iuid="tick:0",
            tick=0,
            bar=0,
            beat=0,
            chord=chord,
            bpm=140.0,
            energy=0.6,
        )
        note = NoteHypothesisIU(
            creator=creator,
            iuid="solo:0",
            grounded_in=tick,
            pitch=65,
            velocity=92,
            duration_beats=1.0,
            bar=0,
            beat=0,
            is_repair=False,
        )
        voicing = ChordVoicingIU(
            creator=creator,
            iuid="comp:0",
            grounded_in=note,
            pitches=(53, 57, 60, 64),
            bar=0,
            beat=0,
            is_repair_adapter=False,
        )
        applause = ApplauseIU(
            creator=creator,
            iuid="aud:0",
            grounded_in=note,
            score=0.85,
            bar=0,
            beat=3,
            reason="earned tension-resolution",
        )
        self.assertIs(note.grounded_in, tick)
        self.assertIs(voicing.grounded_in, note)
        self.assertEqual(applause.score, 0.85)
        self.assertEqual(UpdateType.COMMIT.value, "commit")

        # Verify remaining IU constructors
        bass_iu = BassLineIU(creator=creator, iuid="b:0", grounded_in=tick, pitch=38, bar=0, beat=0, chord=chord)
        drift_iu = DriftWarningIU(creator=creator, iuid="d:0", grounded_in=note, severity=0.6, target_pitch=65, bar=0, beat=0)
        veto_iu = VetoIU(creator=creator, iuid="v:0", grounded_in=note, reason="register_out_of_bounds", safe_pitch=62, bar=0, beat=0)
        cue_iu = CadenceCueIU(creator=creator, iuid="c:0", grounded_in=tick, next_soloist="comping", beats_until_handoff=2, bar=0, beat=2)
        self.assertEqual(bass_iu.pitch, 38)
        self.assertEqual(drift_iu.target_pitch, 65)
        self.assertEqual(veto_iu.safe_pitch, 62)
        self.assertEqual(cue_iu.next_soloist, "comping")


if __name__ == "__main__":
    unittest.main()
