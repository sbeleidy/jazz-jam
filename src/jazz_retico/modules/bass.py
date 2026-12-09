"""BassModule: Walking-bass harmonic anchor, soft drift advisor, and applause-insensitive veto gate."""

from __future__ import annotations

from jazz_retico.ius import (
    BassEventIU,
    BassLineIU,
    DriftWarningIU,
    DrumsEventIU,
    NoteHypothesisIU,
    PhaseTickIU,
    SoloistEventIU,
    VetoIU,
)
from jazz_retico.music import (
    ChordSymbol,
    LeadSheet,
    harmonic_consonance,
    nearest_chord_tone,
)
from jazz_retico.retico_core_compat import AbstractModule, UpdateMessage, UpdateType


class BassModule(AbstractModule):
    """Anchors walking bass harmony and enforces hard/soft invariants without bending to applause."""

    @staticmethod
    def name():
        return "BassModule"

    @staticmethod
    def description():
        return "Walking bass anchor, soft drift advisor, and applause-insensitive hard veto gate."

    @staticmethod
    def input_ius():
        # Deliberately excludes AudienceEventIU: Bass cannot be bribed by applause.
        return [DrumsEventIU, SoloistEventIU]

    @staticmethod
    def output_iu():
        return BassEventIU

    def __init__(
        self,
        lead_sheet: LeadSheet,
        hard_min_pitch: int = 52,
        hard_max_pitch: int = 88,
        soft_consonance_threshold: float = 0.45,
        bass_octave_base: int = 36,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.lead_sheet = lead_sheet
        self.hard_min_pitch = hard_min_pitch
        self.hard_max_pitch = hard_max_pitch
        self.soft_consonance_threshold = soft_consonance_threshold
        self.bass_octave_base = bass_octave_base

        self._current_chord: ChordSymbol = lead_sheet.chord_at(0)
        self._last_bass_pitch: int = bass_octave_base + self._current_chord.root_pc
        self.veto_count = 0
        self.drift_warning_count = 0

    def _choose_walking_pitch(self, chord: ChordSymbol, next_chord: ChordSymbol, beat: int) -> int:
        root_midi = self.bass_octave_base + chord.root_pc
        if root_midi < 36:
            root_midi += 12
        if beat == 0:
            return root_midi
        if beat == 1:
            third_pc = chord.guide_tone_pcs[0]
            cand = self.bass_octave_base + third_pc
            return cand + 12 if cand < root_midi else cand
        if beat == 2:
            fifth_pc = chord.chord_pcs[2]
            cand = self.bass_octave_base + fifth_pc
            return cand + 12 if cand < root_midi else cand
        # Beat 3: smooth chromatic/stepwise approach into next bar's root
        next_root = self.bass_octave_base + next_chord.root_pc
        if next_root < 36:
            next_root += 12
        return next_root - 1 if self._last_bass_pitch <= next_root else next_root + 1

    def _safe_pitch_in_bounds(self, pitch: int, chord: ChordSymbol) -> int:
        clamped = min(self.hard_max_pitch, max(self.hard_min_pitch, pitch))
        resolved = nearest_chord_tone(clamped, chord, prefer_guide=True)
        if resolved < self.hard_min_pitch:
            resolved += 12
        elif resolved > self.hard_max_pitch:
            resolved -= 12
        return resolved

    def process_update(self, update_message):
        out = UpdateMessage()
        for iu, ut in update_message:
            if isinstance(iu, PhaseTickIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                chord = iu.chord or self.lead_sheet.chord_at(iu.bar, iu.beat)
                next_chord = iu.next_chord or self.lead_sheet.next_chord(iu.bar)
                self._current_chord = chord
                pitch = self._choose_walking_pitch(chord, next_chord, iu.beat)
                self._last_bass_pitch = pitch
                bass_iu = self.create_iu(
                    grounded_in=iu,
                    iu_cls=BassLineIU,
                    pitch=pitch,
                    velocity=88 if iu.beat == 0 else 80,
                    chord=chord,
                    bar=iu.bar,
                    beat=iu.beat,
                )
                bass_iu.committed = True
                out.add_iu(bass_iu, UpdateType.COMMIT)

            elif isinstance(iu, NoteHypothesisIU) and ut == UpdateType.ADD and not iu.is_rest:
                chord = self.lead_sheet.chord_at(iu.bar, iu.beat)
                # 1. Hard invariant gate: register bounds or low-register bass collision
                if iu.pitch < self.hard_min_pitch or iu.pitch > self.hard_max_pitch:
                    self.veto_count += 1
                    veto = self.create_iu(
                        grounded_in=iu,
                        iu_cls=VetoIU,
                        reason="register_out_of_bounds",
                        safe_pitch=self._safe_pitch_in_bounds(iu.pitch, chord),
                        bar=iu.bar,
                        beat=iu.beat,
                    )
                    veto.committed = True
                    out.add_iu(veto, UpdateType.ADD)
                    continue

                # 2. Soft invariant check: low consonance -> advisory DriftWarningIU (no rollback!)
                consonance = harmonic_consonance(iu.pitch, chord)
                if consonance < self.soft_consonance_threshold:
                    self.drift_warning_count += 1
                    target = nearest_chord_tone(iu.pitch, chord, prefer_guide=True)
                    drift = self.create_iu(
                        grounded_in=iu,
                        iu_cls=DriftWarningIU,
                        severity=round(1.0 - consonance, 3),
                        target_pitch=target,
                        bar=iu.bar,
                        beat=iu.beat,
                    )
                    drift.committed = True
                    out.add_iu(drift, UpdateType.ADD)

        return out if len(out) > 0 else None
