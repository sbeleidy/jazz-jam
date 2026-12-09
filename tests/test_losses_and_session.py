import unittest

from jazz_retico.losses import DEFAULT_ROLE_PROFILES, attribute_applause_via_grin, evaluate_session_losses
from jazz_retico.music import LeadSheet
from jazz_retico.session import JamSession


class TestLossesAndFullJamSession(unittest.TestCase):
    def test_twelve_bar_jam_session_runs_end_to_end_and_computes_subjective_losses(self):
        session = JamSession(
            lead_sheet=LeadSheet.blues_in_bb(),
            seed=42,
            curveball_ticks={5: 64, 17: 61},  # inject soft outside notes
        )
        summary = session.run_bars(bars=12)

        self.assertEqual(summary["bars"], 12)
        self.assertEqual(summary["total_ticks"], 48)
        self.assertEqual(len(session.recorder.committed_bass), 48)
        self.assertGreaterEqual(len(session.recorder.committed_solo), 40)
        self.assertGreaterEqual(len(session.recorder.committed_comping), 10)
        self.assertGreaterEqual(summary["forward_repairs"], 1)
        self.assertGreaterEqual(len(session.recorder.applauses), 1)

        # Subjective losses exist for every role and Bass strictly ignores audience applause
        losses = evaluate_session_losses(session.recorder, session.lead_sheet)
        self.assertEqual(DEFAULT_ROLE_PROFILES["bass"].beta_audience, 0.0)
        for role in ("soloist", "bass", "drums", "comping"):
            self.assertIn(role, losses["subjective_losses"])
            self.assertGreaterEqual(losses["subjective_losses"][role], 0.0)

        # Provenance credit assignment walks grin links back from ApplauseIU
        credits = attribute_applause_via_grin(session.recorder.applauses)
        self.assertGreater(len(credits), 0)

    def test_bass_firewall_resists_adversarial_applause_on_hard_violations(self):
        # Adversarial audience applauds everything; Soloist injects out-of-bounds pitches (40, 95)
        session = JamSession(
            lead_sheet=LeadSheet.blues_in_bb(),
            seed=9,
            curveball_ticks={2: 40, 10: 95},
            adversarial_applause=True,
        )
        summary = session.run_bars(bars=4)

        self.assertGreaterEqual(summary["bass_vetoes"], 2)
        self.assertGreaterEqual(summary["solo_revokes"], 2)
        # No out-of-bounds note ever survives to COMMIT!
        for note in session.recorder.committed_solo:
            if not note.is_rest:
                self.assertGreaterEqual(note.pitch, session.bass.hard_min_pitch)
                self.assertLessEqual(note.pitch, session.bass.hard_max_pitch)

    def test_realtime_threaded_retico_network_starts_emits_and_stops_cleanly(self):
        # Fast tempo (600 BPM = 0.1s/beat) so threaded test completes in ~0.35s
        session = JamSession(
            lead_sheet=LeadSheet.ii_v_i_vamp(),
            bpm=600.0,
            seed=5,
            realtime=True,
        )
        session.run_realtime(duration_seconds=0.35)
        self.assertGreaterEqual(len(session.recorder.committed_ticks), 2)
        self.assertGreaterEqual(len(session.recorder.committed_bass), 2)


if __name__ == "__main__":
    unittest.main()
