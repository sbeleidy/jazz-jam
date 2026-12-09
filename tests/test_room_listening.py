import unittest

from jazz_retico.music import ChordSymbol
from jazz_retico.room import SharedRoomField


class TestSharedRoomLiveListening(unittest.TestCase):
    def test_decaying_harmonic_belief_cloud_resists_single_passing_note_and_shifts_on_sustained_evidence(self):
        room = SharedRoomField(decay=0.80, initial_root_pc=10)  # Starts near Bb (10)
        # Establish Bb7 gravity (Bb=10, D=2, F=5, Ab=8)
        for p in (46, 62, 65, 68, 70):
            room.observe_note(actor="Bass", pitch=p, tick=0.0, weight=1.2)
        self.assertEqual(room.inferred_root_pc(), 10)

        # A single chromatic passing note (E4=64, pc=4) should NOT snap tonal gravity immediately
        room.tick_decay()
        room.observe_note(actor="Soloist", pitch=64, tick=0.5, weight=0.9)
        self.assertEqual(room.inferred_root_pc(), 10)

        # Sustained evidence in F (F=5, A=9, C=0, Eb=3) smoothly pulls tonal gravity to F (5)
        for step in range(1, 7):
            room.tick_decay()
            for p in (41, 65, 69, 72):
                room.observe_note(actor="Soloist", pitch=p, tick=step * 0.5, weight=1.1)
        self.assertEqual(room.inferred_root_pc(), 5)

    def test_motif_memory_captures_intervals_and_generates_echo_and_inversion_for_next_agent(self):
        room = SharedRoomField()
        # TenorSax plays a clear rising motif: C4(60) -> E4(64) -> G4(67) (+4, +3)
        room.observe_note(actor="TenorSax", pitch=60, tick=0.0)
        room.observe_note(actor="TenorSax", pitch=64, tick=0.5)
        room.observe_note(actor="TenorSax", pitch=67, tick=1.0)

        motif = room.latest_motif(exclude_actor="Trumpet")
        self.assertEqual(motif.actor, "TenorSax")
        self.assertEqual(motif.intervals, (4, 3))

        # Trumpet answers with an echo (preserving upward contour) and an inversion (downward contour)
        chord = ChordSymbol.parse("Cmaj7")
        echo_pitches = room.answer_motif(start_pitch=64, chord=chord, exclude_actor="Trumpet", mode="echo")
        inv_pitches = room.answer_motif(start_pitch=72, chord=chord, exclude_actor="Trumpet", mode="invert")

        self.assertEqual(len(echo_pitches), 3)
        self.assertGreater(echo_pitches[-1], echo_pitches[0])  # rising echo
        self.assertEqual(len(inv_pitches), 3)
        self.assertLess(inv_pitches[-1], inv_pitches[0])       # descending inversion

    def test_predictive_yield_model_rises_on_descending_phrase_ending_and_pause(self):
        room = SharedRoomField()
        # Mid-phrase rising dense climax -> low yield probability (Soloist is holding floor!)
        room.observe_note(actor="TenorSax", pitch=64, tick=0.0)
        room.observe_note(actor="TenorSax", pitch=67, tick=0.5)
        room.observe_note(actor="TenorSax", pitch=71, tick=1.0)
        room.observe_note(actor="TenorSax", pitch=74, tick=1.5)
        climax_yield = room.predict_phrase_yield(bar_in_phrase=1, beat=1.5)
        climax_density = room.rolling_density()

        # Phrase wind-down: descending line + trailing rests near bar 3 beat 3 -> high yield probability!
        room.observe_note(actor="TenorSax", pitch=70, tick=2.0)
        room.observe_note(actor="TenorSax", pitch=67, tick=2.5)
        room.observe_rest(actor="TenorSax", tick=3.0)
        room.observe_rest(actor="TenorSax", tick=3.5)
        ending_yield = room.predict_phrase_yield(bar_in_phrase=3, beat=3.5)

        self.assertGreater(climax_density, 0.7)
        self.assertGreater(ending_yield, climax_yield + 0.25)
        self.assertGreater(ending_yield, 0.65)


if __name__ == "__main__":
    unittest.main()
