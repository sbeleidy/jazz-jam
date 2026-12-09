"""SoloistModule: Fast-path melodic explorer with speculative ADD/REVOKE/COMMIT and forward recovery."""

from __future__ import annotations

import random

from jazz_retico.ius import (
    ApplauseIU,
    AttentionShiftIU,
    AudienceEventIU,
    BassEventIU,
    CadenceCueIU,
    ChordVoicingIU,
    CompingEventIU,
    DriftWarningIU,
    DrumsEventIU,
    FloorYieldIU,
    NoteHypothesisIU,
    PhaseTickIU,
    SoloistEventIU,
    VetoIU,
)
from jazz_retico.music import ChordSymbol, nearest_chord_tone
from jazz_retico.retico_core_compat import AbstractModule, UpdateMessage, UpdateType


class SoloistModule(AbstractModule):
    """Generates jazz melodies incrementally, honoring hard vetoes and repairing soft drifts forward."""

    @staticmethod
    def name():
        return "SoloistModule"

    @staticmethod
    def description():
        return "Foreground melodic improviser with speculative IUs, forward recovery, and applause sensitivity."

    @staticmethod
    def input_ius():
        return [DrumsEventIU, BassEventIU, CompingEventIU, AudienceEventIU]

    @staticmethod
    def output_iu():
        return SoloistEventIU

    def __init__(
        self,
        seed: int = 42,
        risk_appetite: float = 0.25,
        applause_sensitivity: float = 0.35,
        curveball_ticks: dict[int, int] | None = None,
        enable_forward_recovery: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._rng = random.Random(seed)
        self.risk_appetite = risk_appetite
        self.applause_sensitivity = applause_sensitivity
        self.curveball_ticks = dict(curveball_ticks) if curveball_ticks else {}
        self.enable_forward_recovery = enable_forward_recovery

        self._last_pitch = 67  # G4 comfortable horn/sax middle register
        self._current_chord: ChordSymbol | None = None
        self._pending_hypothesis: NoteHypothesisIU | None = None
        self._pending_repair_target: int | None = None
        self._last_comping_pitches: tuple[int, ...] = ()
        self._recent_pitches: list[int] = []
        self._applause_momentum = 0.5
        self._should_yield_next = False

        self.revoked_count = 0
        self.committed_count = 0
        self.repair_count = 0

    def _pick_melody_pitch(self, chord: ChordSymbol, beat: int, energy: float) -> tuple[int, bool, bool]:
        """Return (pitch, is_repair, is_rest)."""
        # 1. Forward recovery takes priority after a soft DriftWarningIU
        if self._pending_repair_target is not None and self.enable_forward_recovery:
            target = self._pending_repair_target
            self._pending_repair_target = None
            return target, True, False

        # 2. Leave musical breathing space occasionally (more likely on beat 3 or low energy)
        rest_prob = 0.28 if beat == 3 else (0.14 if energy < 0.65 else 0.08)
        if beat != 0 and self._rng.random() < rest_prob:
            return self._last_pitch, False, True

        # 3. Build candidate pitches near _last_pitch in horn register [58, 79]
        candidates = []
        for p in range(58, 80):
            pc = p % 12
            step = abs(p - self._last_pitch)
            if step > 9:
                continue
            weight = 0.0
            if pc in chord.guide_tone_pcs:
                weight = 4.5 if beat in (0, 2) else 3.0
            elif pc in chord.chord_pcs:
                weight = 3.0
            elif pc in chord.scale_pcs:
                weight = 1.8 + 1.2 * energy
            else:
                # Chromatic passing tension scaled by risk appetite + applause momentum
                effective_risk = self.risk_appetite * (0.6 + self._applause_momentum)
                weight = 0.8 * effective_risk

            # Subtle attraction toward stepwise voice leading and avoiding stale repeats
            if 1 <= step <= 4:
                weight *= 1.35
            elif step == 0:
                weight *= 0.25
            if p in self._recent_pitches[-2:]:
                weight *= 0.5
            # Echo comping color gently when available
            if any(p % 12 == cp % 12 for cp in self._last_comping_pitches):
                weight *= 1.15

            if weight > 0:
                candidates.append((p, weight))

        total = sum(w for _, w in candidates)
        r = self._rng.uniform(0, total)
        acc = 0.0
        for p, w in candidates:
            acc += w
            if acc >= r:
                return p, False, False
        return nearest_chord_tone(self._last_pitch, chord, prefer_guide=True), False, False

    def commit_pending(self) -> NoteHypothesisIU | None:
        """Commit any un-vetoed speculative NoteHypothesisIU onto the bus."""
        if self._pending_hypothesis is None or self._pending_hypothesis.revoked:
            return None
        iu = self._pending_hypothesis
        self._pending_hypothesis = None
        iu.committed = True
        self.commit(iu)
        self.committed_count += 1
        if not iu.is_rest:
            self._last_pitch = iu.pitch
            self._recent_pitches.append(iu.pitch)
        if iu.is_repair:
            self.repair_count += 1
        self.append(UpdateMessage.from_iu(iu, UpdateType.COMMIT))
        return iu

    def process_update(self, update_message):
        out = UpdateMessage()
        for iu, ut in update_message:
            if isinstance(iu, PhaseTickIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Commit any surviving previous hypothesis before drafting the new beat
                if self._pending_hypothesis is not None and not self._pending_hypothesis.revoked:
                    prev = self._pending_hypothesis
                    self._pending_hypothesis = None
                    prev.committed = True
                    self.commit(prev)
                    self.committed_count += 1
                    if not prev.is_rest:
                        self._last_pitch = prev.pitch
                        self._recent_pitches.append(prev.pitch)
                    if prev.is_repair:
                        self.repair_count += 1
                    out.add_iu(prev, UpdateType.COMMIT)

                self._current_chord = iu.chord
                is_curveball = iu.tick in self.curveball_ticks
                if is_curveball:
                    pitch = self.curveball_ticks[iu.tick]
                    is_repair, is_rest = False, False
                else:
                    pitch, is_repair, is_rest = self._pick_melody_pitch(iu.chord, iu.beat, iu.energy)

                vel = 0 if is_rest else int(min(118, max(72, 82 + 28 * iu.energy + (8 if is_repair else 0))))
                hyp = self.create_iu(
                    grounded_in=iu,
                    iu_cls=NoteHypothesisIU,
                    pitch=pitch,
                    velocity=vel,
                    duration_beats=1.0,
                    bar=iu.bar,
                    beat=iu.beat,
                    is_repair=is_repair,
                    is_curveball=is_curveball,
                    is_rest=is_rest,
                )
                self._pending_hypothesis = hyp
                self.current_output.append(hyp)
                out.add_iu(hyp, UpdateType.ADD)

                if self._should_yield_next and iu.beat == 3:
                    self._should_yield_next = False
                    fy = self.create_iu(grounded_in=iu, iu_cls=FloorYieldIU, bar=iu.bar, beat=iu.beat)
                    fy.committed = True
                    out.add_iu(fy, UpdateType.COMMIT)

            elif isinstance(iu, CadenceCueIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self._should_yield_next = True

            elif isinstance(iu, VetoIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Hard veto from Bass: immediately REVOKE uncommitted note and replace with safe pitch
                target_note = iu.grounded_in
                if isinstance(target_note, NoteHypothesisIU) and target_note is self._pending_hypothesis:
                    self.revoke(target_note)
                    self._pending_hypothesis = None
                    self.revoked_count += 1
                    out.add_iu(target_note, UpdateType.REVOKE)

                    safe_iu = self.create_iu(
                        grounded_in=iu,
                        iu_cls=NoteHypothesisIU,
                        pitch=iu.safe_pitch,
                        velocity=88,
                        duration_beats=1.0,
                        bar=iu.bar,
                        beat=iu.beat,
                        is_repair=True,
                        is_curveball=False,
                        is_rest=False,
                    )
                    self._pending_hypothesis = safe_iu
                    self.current_output.append(safe_iu)
                    out.add_iu(safe_iu, UpdateType.ADD)

            elif isinstance(iu, DriftWarningIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Soft drift advisory: do NOT revoke; queue forward chromatic resolution for next beat
                if self.enable_forward_recovery:
                    self._pending_repair_target = iu.target_pitch

            elif isinstance(iu, ChordVoicingIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self._last_comping_pitches = iu.pitches

            elif isinstance(iu, ApplauseIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Soloist is sensitive to audience applause (raises exploration momentum)
                self._applause_momentum = min(
                    1.0,
                    max(0.1, self._applause_momentum + self.applause_sensitivity * (iu.score - 0.5)),
                )

            elif isinstance(iu, AttentionShiftIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Shift register slightly to refresh audience engagement
                self._last_pitch = 72 if self._last_pitch < 66 else 62

        return out if len(out) > 0 else None
