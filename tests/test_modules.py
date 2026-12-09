import unittest

from jazz_retico.ius import (
    ApplauseIU,
    AttentionShiftIU,
    BassLineIU,
    CadenceCueIU,
    ChordVoicingIU,
    DriftWarningIU,
    FloorYieldIU,
    NoteHypothesisIU,
    PhaseTickIU,
    VetoIU,
)
from jazz_retico.modules.audience import AudienceModule
from jazz_retico.modules.bass import BassModule
from jazz_retico.modules.comping import CompingModule
from jazz_retico.modules.drums import DrumsModule
from jazz_retico.modules.soloist import SoloistModule
from jazz_retico.music import LeadSheet, is_guide_tone
from jazz_retico.retico_core_compat import AbstractConsumingModule, UpdateMessage, UpdateType


class _Collector(AbstractConsumingModule):
    @staticmethod
    def name():
        return "Collector"

    @staticmethod
    def description():
        return "Collects all IUs"

    @staticmethod
    def input_ius():
        return [PhaseTickIU, CadenceCueIU, BassLineIU, DriftWarningIU, VetoIU, NoteHypothesisIU, FloorYieldIU, ChordVoicingIU, ApplauseIU, AttentionShiftIU]

    def __init__(self):
        super().__init__()
        self.events = []

    def process_update(self, update_message):
        for iu, ut in update_message:
            self.events.append((iu, ut))


class TestJazzRoleModules(unittest.TestCase):
    def test_drums_emits_phase_ticks_and_cadence_cues_on_four_bar_boundary(self):
        sheet = LeadSheet.blues_in_bb()
        drums = DrumsModule(lead_sheet=sheet, trade_bars=4)
        sink = _Collector()
        drums.subscribe(sink)

        for _ in range(16):  # 4 bars * 4 beats
            drums.emit_next_tick()
        sink.step_once()

        ticks = [iu for iu, _ in sink.events if isinstance(iu, PhaseTickIU)]
        cues = [iu for iu, _ in sink.events if isinstance(iu, CadenceCueIU)]
        self.assertEqual(len(ticks), 16)
        self.assertEqual(ticks[0].chord.name, "Bb7")
        self.assertEqual(ticks[4].chord.name, "Eb7")
        self.assertGreaterEqual(len(cues), 1)
        self.assertEqual(cues[0].bar, 3)

    def test_bass_walks_chord_roots_emits_soft_drift_warning_and_hard_veto(self):
        sheet = LeadSheet.blues_in_bb()
        drums = DrumsModule(lead_sheet=sheet)
        bass = BassModule(lead_sheet=sheet, hard_min_pitch=52, hard_max_pitch=88)
        sink = _Collector()
        drums.subscribe(bass)
        bass.subscribe(sink)

        # Beat 0 tick -> walking bass root of Bb7 (pc=10)
        drums.emit_next_tick()
        bass.step_once()
        sink.step_once()
        bass_notes = [iu for iu, _ in sink.events if isinstance(iu, BassLineIU)]
        self.assertEqual(len(bass_notes), 1)
        self.assertEqual(bass_notes[0].pitch % 12, sheet.chord_at(0).root_pc)

        # Soft clash: E4 (64) over Bb7 -> DriftWarningIU, NOT VetoIU
        soft_note = NoteHypothesisIU(creator=drums, iuid="s:soft", pitch=64, bar=0, beat=0)
        bass._dispatch_message(UpdateMessage.from_iu(soft_note, UpdateType.ADD))
        sink.step_once()
        drifts = [iu for iu, _ in sink.events if isinstance(iu, DriftWarningIU)]
        vetoes = [iu for iu, _ in sink.events if isinstance(iu, VetoIU)]
        self.assertEqual(len(drifts), 1)
        self.assertEqual(len(vetoes), 0)
        self.assertIn(drifts[0].target_pitch % 12, sheet.chord_at(0).chord_pcs)

        # Hard violation: pitch 40 (colliding in bass register < 52) -> VetoIU
        hard_note = NoteHypothesisIU(creator=drums, iuid="s:hard", pitch=40, bar=0, beat=1)
        bass._dispatch_message(UpdateMessage.from_iu(hard_note, UpdateType.ADD))
        sink.step_once()
        vetoes = [iu for iu, _ in sink.events if isinstance(iu, VetoIU)]
        self.assertEqual(len(vetoes), 1)
        self.assertGreaterEqual(vetoes[0].safe_pitch, 52)

    def test_soloist_revokes_vetoed_note_and_forward_repairs_soft_drift(self):
        sheet = LeadSheet.blues_in_bb()
        drums = DrumsModule(lead_sheet=sheet)
        bass = BassModule(lead_sheet=sheet, hard_min_pitch=52, hard_max_pitch=88)
        # Inject hard violation on tick 0 (pitch 42) and soft curveball on tick 1 (pitch 64 over Bb7)
        soloist = SoloistModule(
            seed=7,
            curveball_ticks={0: 42, 1: 64},
        )
        sink = _Collector()

        drums.subscribe(bass)
        drums.subscribe(soloist)
        soloist.subscribe(bass)
        bass.subscribe(soloist)
        soloist.subscribe(sink)

        # Tick 0: Soloist speculatively ADDs 42 -> Bass vetoes -> Soloist REVOKES 42 & commits safe pitch
        drums.emit_next_tick()
        bass.step_once()
        soloist.step_once()  # emits speculative ADD(42)
        bass.step_once()     # emits VetoIU
        soloist.step_once()  # processes VetoIU -> emits REVOKE(42) + ADD/COMMIT(safe)
        soloist.commit_pending()
        sink.step_once()

        revoked = [iu for iu, ut in sink.events if isinstance(iu, NoteHypothesisIU) and ut == UpdateType.REVOKE]
        committed = [iu for iu, ut in sink.events if isinstance(iu, NoteHypothesisIU) and ut == UpdateType.COMMIT]
        self.assertTrue(any(iu.pitch == 42 for iu in revoked))
        self.assertTrue(all(iu.pitch >= 52 for iu in committed))

        # Tick 1: Soloist plays soft curveball 64 (committed), Bass emits DriftWarningIU
        drums.emit_next_tick()
        bass.step_once()
        soloist.step_once()
        bass.step_once()
        soloist.step_once()
        soloist.commit_pending()

        # Tick 2: Soloist forward-repairs onto guide/chord tone without rolling back tick 1
        drums.emit_next_tick()
        bass.step_once()
        soloist.step_once()
        soloist.commit_pending()
        sink.step_once()

        repairs = [
            iu for iu, ut in sink.events
            if isinstance(iu, NoteHypothesisIU) and ut == UpdateType.COMMIT and iu.is_repair
        ]
        self.assertGreaterEqual(len(repairs), 1)
        self.assertIn(repairs[0].pitch % 12, sheet.chord_at(0).chord_pcs)

    def test_comping_emits_repair_adapter_and_cascades_revoke_via_grounded_in(self):
        sheet = LeadSheet.blues_in_bb()
        drums = DrumsModule(lead_sheet=sheet)
        comping = CompingModule(seed=3)
        sink = _Collector()

        drums.subscribe(comping)
        comping.subscribe(sink)

        drums.emit_next_tick()
        comping.step_once()

        # Simulate speculative Soloist note + DriftWarning -> Comping emits repair adapter grounded in note
        bad_note = NoteHypothesisIU(creator=drums, iuid="solo:bad", pitch=64, bar=0, beat=1)
        drift = DriftWarningIU(creator=drums, iuid="bass:drift", grounded_in=bad_note, severity=0.7, target_pitch=65, bar=0, beat=1)
        comping._dispatch_message(UpdateMessage.from_iu(bad_note, UpdateType.ADD))
        comping._dispatch_message(UpdateMessage.from_iu(drift, UpdateType.ADD))
        sink.step_once()

        adapters = [iu for iu, ut in sink.events if isinstance(iu, ChordVoicingIU) and ut == UpdateType.ADD and iu.is_repair_adapter]
        self.assertEqual(len(adapters), 1)
        self.assertIs(adapters[0].grounded_in, bad_note)

        # If Soloist revokes bad_note before commit, Comping revokes its grounded repair adapter!
        comping._dispatch_message(UpdateMessage.from_iu(bad_note, UpdateType.REVOKE))
        sink.step_once()
        revoked_voicings = [iu for iu, ut in sink.events if isinstance(iu, ChordVoicingIU) and ut == UpdateType.REVOKE]
        self.assertIn(adapters[0], revoked_voicings)
        self.assertTrue(adapters[0].revoked)

    def test_audience_emits_delayed_applause_for_earned_tension_resolution(self):
        sheet = LeadSheet.blues_in_bb()
        drums = DrumsModule(lead_sheet=sheet)
        audience = AudienceModule(phrase_bars=2, reaction_lag_beats=1)
        sink = _Collector()
        drums.subscribe(audience)
        audience.subscribe(sink)

        # Feed 2 bars (8 beats) of varied committed notes including a tension + forward repair
        pitches = [62, 65, 68, 70, 64, 65, 67, 70]  # includes guide tones + curveball 64 -> repair 65
        for idx, p in enumerate(pitches):
            drums.emit_next_tick()
            audience.step_once()
            note = NoteHypothesisIU(
                creator=drums,
                iuid=f"solo:{idx}",
                pitch=p,
                bar=idx // 4,
                beat=idx % 4,
                is_curveball=(idx == 4),
                is_repair=(idx == 5),
            )
            audience._dispatch_message(UpdateMessage.from_iu(note, UpdateType.COMMIT))
        # Advance 2 more beats to trigger delayed applause release
        for _ in range(2):
            drums.emit_next_tick()
            audience.step_once()
        sink.step_once()

        applauses = [iu for iu, _ in sink.events if isinstance(iu, ApplauseIU)]
        self.assertGreaterEqual(len(applauses), 1)
        self.assertGreater(applauses[0].score, 0.5)


if __name__ == "__main__":
    unittest.main()
