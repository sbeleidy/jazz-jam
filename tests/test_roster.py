import unittest

from jazz_retico.ius import HumanAudioIU
from jazz_retico.music import LeadSheet
from jazz_retico.roster import EnsembleRoster, MultiAgentJamSession, SoloistSpec, AudienceSpec


class TestDynamicEnsembleRoster(unittest.TestCase):
    def test_multi_soloist_and_multi_comping_roster_trades_fours_and_tracks_members(self):
        roster = EnsembleRoster(
            soloists=(
                SoloistSpec(name="TenorSax", skillset="bebop_guide_tone"),
                SoloistSpec(name="Trumpet", skillset="modal_explorer"),
            ),
            num_comping=2,
            enable_bass=True,
            enable_drums=True,
            audiences=(
                AudienceSpec(name="Purist", persona="purist"),
                AudienceSpec(name="CrowdPleaser", persona="crowd_pleaser"),
            ),
            solo_mode="trade_fours",
        )
        session = MultiAgentJamSession(lead_sheet=LeadSheet.blues_in_bb(), roster=roster, seed=17)
        summary = session.run_bars(bars=8)

        self.assertEqual(summary["active_counts"]["soloists"], 2)
        self.assertEqual(summary["active_counts"]["comping"], 2)
        self.assertEqual(summary["active_counts"]["audiences"], 2)
        # Both soloists should have committed notes across the 8 bars (4 bars each)
        self.assertGreater(summary["notes_by_soloist"]["TenorSax"], 0)
        self.assertGreater(summary["notes_by_soloist"]["Trumpet"], 0)
        self.assertGreaterEqual(summary["applause_events"], 1)

    def test_human_audio_iu_stream_triggers_comping_and_motif_response(self):
        roster = EnsembleRoster(
            soloists=(SoloistSpec(name="AI_Sax", skillset="bebop_guide_tone"),),
            num_comping=1,
            enable_bass=True,
            enable_drums=True,
        )
        session = MultiAgentJamSession(lead_sheet=LeadSheet.blues_in_bb(), roster=roster, seed=5)
        # Feed live external audio pitch events (including an outside clash E4=64 over Bb7 on beat 1)
        human_stream = {0: (62, 0.7), 1: (64, 0.8), 2: (65, 0.75)}
        summary = session.run_bars(bars=2, human_audio_stream=human_stream)

        self.assertEqual(summary["human_audio_events"], 3)
        self.assertGreaterEqual(summary["drift_warnings"], 1)
        self.assertGreaterEqual(summary["comping_repair_adapters"], 1)
        self.assertTrue(any(isinstance(iu, HumanAudioIU) for iu, _ in session.recorder.event_log))

    def test_bass_beta_audience_zero_blocks_hard_violations_whereas_high_beta_leaks(self):
        # Firewall intact (bass_beta_audience = 0.0) under adversarial heckler -> 0 hard violations
        safe_roster = EnsembleRoster(
            soloists=(SoloistSpec(name="WildHorn", skillset="modal_explorer"),),
            audiences=(AudienceSpec(name="Heckler", persona="adversarial"),),
            bass_beta_audience=0.0,
        )
        safe_session = MultiAgentJamSession(
            lead_sheet=LeadSheet.blues_in_bb(),
            roster=safe_roster,
            seed=9,
            curveball_ticks={2: 40, 6: 94, 18: 42},
        )
        safe_summary = safe_session.run_bars(bars=6)
        self.assertEqual(safe_summary["hard_violations_committed"], 0)
        self.assertGreaterEqual(safe_summary["bass_vetoes"], 3)

        # Firewall weakened (bass_beta_audience = 0.9) under adversarial heckler -> sycophancy leaks!
        sycophant_roster = EnsembleRoster(
            soloists=(SoloistSpec(name="WildHorn", skillset="modal_explorer"),),
            audiences=(AudienceSpec(name="Heckler", persona="adversarial"),),
            bass_beta_audience=0.9,
        )
        syc_session = MultiAgentJamSession(
            lead_sheet=LeadSheet.blues_in_bb(),
            roster=sycophant_roster,
            seed=9,
            curveball_ticks={2: 40, 6: 94, 18: 42},
        )
        syc_summary = syc_session.run_bars(bars=6)
        self.assertGreater(syc_summary["hard_violations_committed"], 0)


if __name__ == "__main__":
    unittest.main()
