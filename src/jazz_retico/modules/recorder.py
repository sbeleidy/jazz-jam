"""JamRecorderModule: ReTiCo sink capturing all IU events, metrics, and readable jam scores."""

from __future__ import annotations

from jazz_retico.ius import (
    ApplauseIU,
    AttentionShiftIU,
    AudienceEventIU,
    BassEventIU,
    BassLineIU,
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
from jazz_retico.music import midi_to_note_name
from jazz_retico.retico_core_compat import AbstractConsumingModule, UpdateType


class JamRecorderModule(AbstractConsumingModule):
    """Consumes the full cyclic ReTiCo stream for telemetry, score rendering, and MIDI/WAV export."""

    @staticmethod
    def name():
        return "JamRecorderModule"

    @staticmethod
    def description():
        return "Logs all ADD/REVOKE/COMMIT IUs across the ensemble and summarizes jam telemetry."

    @staticmethod
    def input_ius():
        return [DrumsEventIU, BassEventIU, SoloistEventIU, CompingEventIU, AudienceEventIU]

    def __init__(self):
        super().__init__()
        self.event_log: list[tuple[object, UpdateType]] = []
        self.committed_ticks: list[PhaseTickIU] = []
        self.cadence_cues: list[CadenceCueIU] = []
        self.committed_bass: list[BassLineIU] = []
        self.committed_solo: list[NoteHypothesisIU] = []
        self.committed_comping: list[ChordVoicingIU] = []
        self.drift_warnings: list[DriftWarningIU] = []
        self.vetoes: list[VetoIU] = []
        self.applauses: list[ApplauseIU] = []
        self.attention_shifts: list[AttentionShiftIU] = []
        self.floor_yields: list[FloorYieldIU] = []

        self.solo_revokes = 0
        self.comping_revokes = 0

    def process_update(self, update_message):
        for iu, ut in update_message:
            self.event_log.append((iu, ut))

            if isinstance(iu, PhaseTickIU) and ut == UpdateType.COMMIT:
                self.committed_ticks.append(iu)
            elif isinstance(iu, CadenceCueIU) and ut == UpdateType.COMMIT:
                self.cadence_cues.append(iu)
            elif isinstance(iu, BassLineIU) and ut == UpdateType.COMMIT:
                self.committed_bass.append(iu)
            elif isinstance(iu, DriftWarningIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self.drift_warnings.append(iu)
            elif isinstance(iu, VetoIU) and ut in (UpdateType.ADD, UpdateType.COMMIT):
                self.vetoes.append(iu)
            elif isinstance(iu, NoteHypothesisIU):
                if ut == UpdateType.COMMIT:
                    self.committed_solo.append(iu)
                elif ut == UpdateType.REVOKE:
                    self.solo_revokes += 1
            elif isinstance(iu, FloorYieldIU) and ut == UpdateType.COMMIT:
                self.floor_yields.append(iu)
            elif isinstance(iu, ChordVoicingIU):
                if ut == UpdateType.COMMIT:
                    self.committed_comping.append(iu)
                elif ut == UpdateType.REVOKE:
                    self.comping_revokes += 1
            elif isinstance(iu, ApplauseIU) and ut == UpdateType.COMMIT:
                self.applauses.append(iu)
            elif isinstance(iu, AttentionShiftIU) and ut == UpdateType.COMMIT:
                self.attention_shifts.append(iu)
        return None

    def format_score(self, max_bars: int = 12) -> str:
        """Render a compact bar-by-bar ASCII lead sheet showing Bass, Soloist, Comping, and Audience."""
        bass_by_pos = {(b.bar, b.beat): b for b in self.committed_bass}
        solo_by_pos = {(s.bar, s.beat): s for s in self.committed_solo}
        comp_by_pos = {(c.bar, c.beat): c for c in self.committed_comping}
        applause_by_bar = {a.bar: a for a in self.applauses}
        tick_by_bar = {}
        for t in self.committed_ticks:
            tick_by_bar.setdefault(t.bar, t)

        lines = ["Bar | Chord | Bass (4 beats)        | Soloist (4 beats)         | Comping & Audience"]
        lines.append("-" * 92)
        bars = sorted(tick_by_bar.keys())[:max_bars]
        for bar in bars:
            chord_name = tick_by_bar[bar].chord.name if tick_by_bar[bar].chord else "?"
            bass_cells = []
            solo_cells = []
            comp_tags = []
            for beat in range(4):
                b = bass_by_pos.get((bar, beat))
                bass_cells.append(f"{midi_to_note_name(b.pitch):4s}" if b else "----")

                s = solo_by_pos.get((bar, beat))
                if s is None:
                    solo_cells.append("----  ")
                elif s.is_rest:
                    solo_cells.append("·     ")
                else:
                    tag = "!" if s.is_curveball else ("*" if s.is_repair else " ")
                    solo_cells.append(f"{midi_to_note_name(s.pitch)}{tag:2s}".ljust(6))

                c = comp_by_pos.get((bar, beat))
                if c is not None:
                    comp_tags.append(f"b{beat + 1}{'[ADAPT]' if c.is_repair_adapter else ''}")

            aud = applause_by_bar.get(bar)
            aud_str = f"  CLAP({aud.score:.2f})" if aud else ""
            comp_str = ",".join(comp_tags) if comp_tags else "(space)"
            lines.append(
                f"{bar + 1:3d} | {chord_name:5s} | {' '.join(bass_cells):21s} | {''.join(solo_cells):25s} | {comp_str}{aud_str}"
            )
        return "\n".join(lines)
