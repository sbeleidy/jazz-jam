"""CompingModule: Reactive harmonic scaffolder optimizing counterfactual lift over silence."""

from __future__ import annotations

import random

from jazz_retico.ius import (
    BassEventIU,
    ChordVoicingIU,
    CompingEventIU,
    DriftWarningIU,
    DrumsEventIU,
    NoteHypothesisIU,
    PhaseTickIU,
    SoloistEventIU,
)
from jazz_retico.music import ChordSymbol, chord_voicing_pitches, harmonic_consonance
from jazz_retico.retico_core_compat import AbstractModule, UpdateMessage, UpdateType


class CompingModule(AbstractModule):
    """Listens to partial Soloist IUs, comps in breathing room, and re-harmonizes soft drifts."""

    @staticmethod
    def name():
        return "CompingModule"

    @staticmethod
    def description():
        return "Reactive comping voicings with counterfactual silence gating and grounded_in revocation."

    @staticmethod
    def input_ius():
        return [DrumsEventIU, BassEventIU, SoloistEventIU]

    @staticmethod
    def output_iu():
        return CompingEventIU

    def __init__(self, seed: int = 11, lift_threshold: float = 0.25, **kwargs):
        super().__init__(**kwargs)
        self._rng = random.Random(seed)
        self.lift_threshold = lift_threshold

        self._current_chord: ChordSymbol | None = None
        self._current_beat = 0
        self._current_bar = 0
        self._current_energy = 0.6
        self._pending_by_ground: dict[str, ChordVoicingIU] = {}

        self.voicing_count = 0
        self.silence_count = 0
        self.repair_adapter_count = 0
        self.revoked_count = 0

    def _estimate_counterfactual_lift(self, note: NoteHypothesisIU, chord: ChordSymbol) -> float:
        """Estimate marginal value of comping here vs. staying silent."""
        if note.is_rest:
            return 0.75  # High lift: fill open breathing space behind the soloist
        if note.beat == 0:
            return 0.55  # Establish new chord color on downbeat
        if note.beat in (1, 3):
            consonance = harmonic_consonance(note.pitch, chord)
            # Syncopated Charleston/comping lift; higher if soloist is slightly outside
            return 0.35 + (0.25 if consonance < 0.7 else 0.0)
        # Beat 2 with dense consonant soloist phrase -> stay out of the way!
        return 0.1

    def process_update(self, update_message):
        out = UpdateMessage()
        for iu, ut in update_message:
            if isinstance(iu, PhaseTickIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self._current_chord = iu.chord
                self._current_bar = iu.bar
                self._current_beat = iu.beat
                self._current_energy = iu.energy

            elif isinstance(iu, NoteHypothesisIU) and ut == UpdateType.ADD:
                if self._current_chord is None:
                    continue
                lift = self._estimate_counterfactual_lift(iu, self._current_chord)
                if lift >= self.lift_threshold:
                    pitches = chord_voicing_pitches(self._current_chord, center_midi=57)
                    voicing = self.create_iu(
                        grounded_in=iu,
                        iu_cls=ChordVoicingIU,
                        pitches=pitches,
                        velocity=int(64 + 18 * self._current_energy),
                        duration_beats=1.5 if iu.is_rest else 0.75,
                        bar=iu.bar,
                        beat=iu.beat,
                        is_repair_adapter=False,
                        counterfactual_lift=round(lift, 3),
                    )
                    self._pending_by_ground[iu.iuid] = voicing
                    self.current_output.append(voicing)
                    out.add_iu(voicing, UpdateType.ADD)
                else:
                    self.silence_count += 1

            elif isinstance(iu, NoteHypothesisIU) and ut == UpdateType.REVOKE:
                # Cascade revoke via grounded_in link if Soloist retracted its speculative note
                dependent = self._pending_by_ground.pop(iu.iuid, None)
                if dependent is not None and not dependent.committed:
                    self.revoke(dependent)
                    self.revoked_count += 1
                    out.add_iu(dependent, UpdateType.REVOKE)

            elif isinstance(iu, NoteHypothesisIU) and ut == UpdateType.COMMIT:
                dependent = self._pending_by_ground.pop(iu.iuid, None)
                if dependent is not None and not dependent.revoked:
                    dependent.committed = True
                    self.commit(dependent)
                    self.voicing_count += 1
                    out.add_iu(dependent, UpdateType.COMMIT)

            elif isinstance(iu, DriftWarningIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                # Emit a re-harmonizing RepairAdapterIU voicing bridging the soloist's outside note
                source_note = iu.grounded_in
                if not isinstance(source_note, NoteHypothesisIU) or self._current_chord is None:
                    continue
                base_voicing = list(chord_voicing_pitches(self._current_chord, center_midi=57))
                # Include a color tone close to the target resolution to bridge the clash harmonically
                bridge_pitch = (iu.target_pitch - 12) if iu.target_pitch > 64 else iu.target_pitch
                if bridge_pitch not in base_voicing:
                    base_voicing.append(bridge_pitch)
                adapter = self.create_iu(
                    grounded_in=source_note,
                    iu_cls=ChordVoicingIU,
                    pitches=tuple(sorted(set(base_voicing))),
                    velocity=76,
                    duration_beats=1.0,
                    bar=iu.bar,
                    beat=iu.beat,
                    is_repair_adapter=True,
                    counterfactual_lift=0.85,
                )
                # Replace any pending plain voicing for this note so revoke cascades cleanly
                prev = self._pending_by_ground.pop(source_note.iuid, None)
                if prev is not None and not prev.committed:
                    self.revoke(prev)
                    self.revoked_count += 1
                    out.add_iu(prev, UpdateType.REVOKE)
                self._pending_by_ground[source_note.iuid] = adapter
                self.current_output.append(adapter)
                self.repair_adapter_count += 1
                out.add_iu(adapter, UpdateType.ADD)

        return out if len(out) > 0 else None
