"""DrumsModule: Pacer, shared beat clock, energy regulator, and floor-handoff cuer."""

from __future__ import annotations

import time

from jazz_retico.ius import (
    ApplauseIU,
    AttentionShiftIU,
    AudienceEventIU,
    CadenceCueIU,
    DrumsEventIU,
    FloorYieldIU,
    PhaseTickIU,
    SoloistEventIU,
)
from jazz_retico.music import LeadSheet
from jazz_retico.retico_core_compat import AbstractModule, UpdateMessage, UpdateType


class DrumsModule(AbstractModule):
    """Paces the jam session on a shared beat grid and signals trading-fours transitions."""

    @staticmethod
    def name():
        return "DrumsModule"

    @staticmethod
    def description():
        return "Shared pulse clock, room-energy regulator, and floor-handoff scheduler."

    @staticmethod
    def input_ius():
        return [AudienceEventIU, SoloistEventIU]

    @staticmethod
    def output_iu():
        return DrumsEventIU

    def __init__(
        self,
        lead_sheet: LeadSheet,
        bpm: float | None = None,
        trade_bars: int = 4,
        soloist_rotation: tuple[str, ...] = ("soloist", "comping"),
        realtime: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.lead_sheet = lead_sheet
        self.bpm = float(bpm if bpm is not None else lead_sheet.default_bpm)
        self.trade_bars = max(1, trade_bars)
        self.soloist_rotation = soloist_rotation
        self.realtime = realtime

        self.tick = 0
        self.energy = 0.6
        self._rotation_idx = 0
        self._pending_yield = False
        self._last_tick_time = 0.0

    @property
    def active_soloist(self) -> str:
        return self.soloist_rotation[self._rotation_idx % len(self.soloist_rotation)]

    def process_update(self, update_message):
        for iu, ut in update_message:
            if ut not in (UpdateType.ADD, UpdateType.COMMIT):
                continue
            if isinstance(iu, ApplauseIU):
                # Positive applause lifts room energy gently within [0.35, 0.95]
                self.energy = min(0.95, max(0.35, self.energy + 0.12 * (iu.score - 0.5)))
            elif isinstance(iu, AttentionShiftIU):
                self.energy = min(0.95, max(0.35, self.energy + iu.delta_energy))
            elif isinstance(iu, FloorYieldIU):
                self._pending_yield = True
        return None

    def _drum_pattern_for_beat(self, bar: int, beat: int) -> str:
        if (bar + 1) % self.trade_bars == 0 and beat == self.lead_sheet.beats_per_bar - 1:
            return "fill"
        if beat in (1, 3):
            return "hihat_2_4"
        if beat == 0:
            return "ride_kick"
        return "ride"

    def emit_next_tick(self) -> PhaseTickIU:
        """Advance the shared clock by one beat and append PhaseTickIU (plus CadenceCueIU if due)."""
        beats_per_bar = self.lead_sheet.beats_per_bar
        bar = self.tick // beats_per_bar
        beat = self.tick % beats_per_bar

        # Rotate floor cleanly on bar boundary if a handoff was cued or yielded
        if self.tick > 0 and beat == 0 and (bar % self.trade_bars == 0 or self._pending_yield):
            self._rotation_idx = (self._rotation_idx + 1) % len(self.soloist_rotation)
            self._pending_yield = False

        chord = self.lead_sheet.chord_at(bar, beat)
        next_chord = self.lead_sheet.next_chord(bar)
        drum_hit = self._drum_pattern_for_beat(bar, beat)

        tick_iu = self.create_iu(
            iu_cls=PhaseTickIU,
            tick=self.tick,
            bar=bar,
            beat=beat,
            chord=chord,
            next_chord=next_chord,
            bpm=self.bpm,
            energy=self.energy,
            active_soloist=self.active_soloist,
            drum_hit=drum_hit,
        )
        tick_iu.committed = True
        um = UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT)

        # Emit CadenceCueIU two beats before a trading-fours boundary
        bars_in_cycle = bar % self.trade_bars
        if bars_in_cycle == self.trade_bars - 1 and beat == beats_per_bar - 2:
            next_solo = self.soloist_rotation[(self._rotation_idx + 1) % len(self.soloist_rotation)]
            cue = self.create_iu(
                grounded_in=tick_iu,
                iu_cls=CadenceCueIU,
                next_soloist=next_solo,
                beats_until_handoff=2,
                bar=bar,
                beat=beat,
            )
            cue.committed = True
            um.add_iu(cue, UpdateType.COMMIT)

        self.append(um)
        self.tick += 1
        return tick_iu

    def _run(self):
        self.prepare_run()
        self._is_running = True
        self._last_tick_time = time.time()
        while self._is_running:
            self.step_once()
            if self.realtime:
                beat_sec = 60.0 / max(40.0, self.bpm)
                now = time.time()
                if now - self._last_tick_time >= beat_sec:
                    self._last_tick_time = now
                    with self.mutex:
                        self.emit_next_tick()
            time.sleep(self._sleep_interval)
        self.shutdown()
