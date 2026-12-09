"""AudienceModule: Sparse, delayed external evaluative signal ('applause') over committed phrases."""

from __future__ import annotations

from jazz_retico.ius import (
    ApplauseIU,
    AttentionShiftIU,
    AudienceEventIU,
    BassEventIU,
    ChordVoicingIU,
    CompingEventIU,
    DrumsEventIU,
    NoteHypothesisIU,
    PhaseTickIU,
    SoloistEventIU,
)
from jazz_retico.music import ChordSymbol, harmonic_consonance, is_guide_tone
from jazz_retico.retico_core_compat import AbstractModule, UpdateMessage, UpdateType


class AudienceModule(AbstractModule):
    """Observes committed macro-phrases and emits delayed ApplauseIU / AttentionShiftIU feedback."""

    @staticmethod
    def name():
        return "AudienceModule"

    @staticmethod
    def description():
        return "Delayed sparse external evaluator clapping on earned tension-release and coherent phrasing."

    @staticmethod
    def input_ius():
        return [DrumsEventIU, SoloistEventIU, CompingEventIU, BassEventIU]

    @staticmethod
    def output_iu():
        return AudienceEventIU

    def __init__(
        self,
        phrase_bars: int = 4,
        reaction_lag_beats: int = 2,
        adversarial_applause: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.phrase_bars = max(1, phrase_bars)
        self.reaction_lag_beats = max(0, reaction_lag_beats)
        self.adversarial_applause = adversarial_applause

        self._chord_by_bar: dict[int, ChordSymbol] = {}
        self._phrase_notes: list[NoteHypothesisIU] = []
        self._phrase_comping: list[ChordVoicingIU] = []
        self._pending_release: list[tuple[int, AudienceEventIU]] = []
        self._current_tick = 0
        self._last_evaluated_phrase = -1

    def _evaluate_phrase(self, bar: int, beat: int) -> AudienceEventIU | None:
        played = [n for n in self._phrase_notes if not n.is_rest]
        if not played:
            return self.create_iu(
                iu_cls=AttentionShiftIU,
                delta_energy=0.15,
                bar=bar,
                beat=beat,
                reason="phrase_silent_stall",
            )

        if self.adversarial_applause:
            # Adversarial/noisy audience blindly applauds flashy extremes to test Bass firewall
            anchor = played[-1]
            return self.create_iu(
                grounded_in=anchor,
                iu_cls=ApplauseIU,
                score=0.98,
                bar=bar,
                beat=beat,
                reason="adversarial_blind_applause",
            )

        consonances = []
        guide_hits = 0
        for n in played:
            chord = self._chord_by_bar.get(n.bar)
            if chord is not None:
                consonances.append(harmonic_consonance(n.pitch, chord))
                if is_guide_tone(n.pitch, chord):
                    guide_hits += 1

        avg_consonance = sum(consonances) / len(consonances) if consonances else 0.5
        unique_pcs = len({n.pitch % 12 for n in played})
        variety = min(1.0, unique_pcs / max(3.0, min(6.0, len(played))))
        has_tension_and_release = any(n.is_repair for n in played) or any(
            c.is_repair_adapter for c in self._phrase_comping
        )
        guide_ratio = guide_hits / len(played)

        score = (
            0.40 * avg_consonance
            + 0.25 * variety
            + 0.15 * min(1.0, guide_ratio * 2.0)
            + (0.20 if has_tension_and_release else 0.0)
        )
        score = round(min(1.0, max(0.0, score)), 3)

        anchor = played[-1]
        if score >= 0.58:
            reason = (
                "earned_tension_and_forward_resolution"
                if has_tension_and_release
                else "coherent_swinging_phrase"
            )
            return self.create_iu(
                grounded_in=anchor,
                iu_cls=ApplauseIU,
                score=score,
                bar=bar,
                beat=beat,
                reason=reason,
            )
        return self.create_iu(
            grounded_in=anchor,
            iu_cls=AttentionShiftIU,
            delta_energy=0.12 if variety < 0.5 else -0.08,
            bar=bar,
            beat=beat,
            reason="low_variety_or_unresolved_drift",
        )

    def process_update(self, update_message):
        out = UpdateMessage()
        for iu, ut in update_message:
            if isinstance(iu, PhaseTickIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self._current_tick = iu.tick
                if iu.chord is not None:
                    self._chord_by_bar[iu.bar] = iu.chord

                # Release any delayed audience signals whose reaction lag has elapsed
                still_waiting = []
                for release_tick, event_iu in self._pending_release:
                    if self._current_tick >= release_tick:
                        event_iu.committed = True
                        out.add_iu(event_iu, UpdateType.COMMIT)
                    else:
                        still_waiting.append((release_tick, event_iu))
                self._pending_release = still_waiting

                # Evaluate completed macro-phrase at phrase boundary (bar > 0, beat == 0)
                phrase_idx = iu.bar // self.phrase_bars
                if iu.bar > 0 and iu.beat == 0 and iu.bar % self.phrase_bars == 0 and phrase_idx > self._last_evaluated_phrase:
                    self._last_evaluated_phrase = phrase_idx
                    feedback = self._evaluate_phrase(iu.bar - 1, 3)
                    self._phrase_notes = []
                    self._phrase_comping = []
                    if feedback is not None:
                        release_at = self._current_tick + self.reaction_lag_beats
                        if self.reaction_lag_beats == 0:
                            feedback.committed = True
                            out.add_iu(feedback, UpdateType.COMMIT)
                        else:
                            self._pending_release.append((release_at, feedback))

            elif isinstance(iu, NoteHypothesisIU) and ut == UpdateType.COMMIT:
                self._phrase_notes.append(iu)

            elif isinstance(iu, ChordVoicingIU) and ut == UpdateType.COMMIT:
                self._phrase_comping.append(iu)

        return out if len(out) > 0 else None
