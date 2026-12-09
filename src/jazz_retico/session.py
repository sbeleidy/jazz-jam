"""JamSession: Wires the five ReTiCo jazz role modules into a cyclic real-time or step-driven network."""

from __future__ import annotations

import time

from jazz_retico.losses import attribute_applause_via_grin, evaluate_session_losses
from jazz_retico.modules.audience import AudienceModule
from jazz_retico.modules.bass import BassModule
from jazz_retico.modules.comping import CompingModule
from jazz_retico.modules.drums import DrumsModule
from jazz_retico.modules.recorder import JamRecorderModule
from jazz_retico.modules.soloist import SoloistModule
from jazz_retico.music import LeadSheet


class JamSession:
    """Full cyclic ReTiCo jazz ensemble supporting deterministic tick runs and real-time threads."""

    def __init__(
        self,
        lead_sheet: LeadSheet | None = None,
        bpm: float | None = None,
        seed: int = 42,
        trade_bars: int = 4,
        curveball_ticks: dict[int, int] | None = None,
        enable_forward_recovery: bool = True,
        adversarial_applause: bool = False,
        realtime: bool = False,
    ):
        self.lead_sheet = lead_sheet or LeadSheet.blues_in_bb()
        self.bpm = float(bpm if bpm is not None else self.lead_sheet.default_bpm)

        self.drums = DrumsModule(
            lead_sheet=self.lead_sheet,
            bpm=self.bpm,
            trade_bars=trade_bars,
            realtime=realtime,
        )
        self.bass = BassModule(lead_sheet=self.lead_sheet)
        self.soloist = SoloistModule(
            seed=seed,
            curveball_ticks=curveball_ticks,
            enable_forward_recovery=enable_forward_recovery,
        )
        self.comping = CompingModule(seed=seed + 1)
        self.audience = AudienceModule(
            phrase_bars=trade_bars,
            reaction_lag_beats=1,
            adversarial_applause=adversarial_applause,
        )
        self.recorder = JamRecorderModule()

        self._wire_network()

    def _wire_network(self):
        # Drums broadcasts shared pulse & cadence cues to everyone
        for consumer in (self.bass, self.soloist, self.comping, self.audience, self.recorder):
            self.drums.subscribe(consumer)

        # Bass sends walking bass, soft DriftWarningIU, and hard VetoIU to peers
        for consumer in (self.soloist, self.comping, self.audience, self.recorder):
            self.bass.subscribe(consumer)

        # Soloist streams speculative ADD / REVOKE / COMMIT melody IUs and FloorYieldIU
        for consumer in (self.bass, self.comping, self.audience, self.drums, self.recorder):
            self.soloist.subscribe(consumer)

        # Comping sends reactive voicings & repair adapters back into the loop
        for consumer in (self.soloist, self.audience, self.recorder):
            self.comping.subscribe(consumer)

        # Audience sends sparse delayed applause ONLY to Soloist, Drums, and Recorder—
        # deliberately NOT to Bass (architectural anti-sycophancy firewall).
        for consumer in (self.soloist, self.drums, self.recorder):
            self.audience.subscribe(consumer)

    def _drain_cycles(self, rounds: int = 4):
        """Propagate queued ReTiCo messages around the cyclic bus until quiescent."""
        modules = (self.bass, self.soloist, self.comping, self.audience, self.drums, self.recorder)
        for _ in range(rounds):
            moved = 0
            for mod in modules:
                moved += mod.step_once()
            if moved == 0:
                break

    def step_beat(self):
        """Advance one musical beat through speculative ADD -> Veto/Drift -> COMMIT propagation."""
        self.drums.emit_next_tick()
        # Speculative round: Bass walks, Soloist emits ADD, Bass checks hard/soft invariants,
        # Soloist handles any VetoIU (REVOKE + safe ADD), Comping reacts to partial stream.
        self._drain_cycles(rounds=5)
        # Finalize surviving uncommitted Soloist hypothesis and cascade COMMIT to Comping & Audience
        self.soloist.commit_pending()
        self._drain_cycles(rounds=4)

    def run_bars(self, bars: int = 12) -> dict:
        """Deterministically simulate ``bars`` bars of 4/4 jazz improvisation and return metrics."""
        total_ticks = bars * self.lead_sheet.beats_per_bar
        for _ in range(total_ticks):
            self.step_beat()
        # Flush one extra cycle for delayed audience feedback at the final bar boundary
        self.audience.step_once()
        self.recorder.step_once()
        return self.summarize(bars=bars)

    def run_realtime(self, duration_seconds: float = 1.0) -> dict:
        """Run the actual multi-threaded ReTiCo network asynchronously for ``duration_seconds``."""
        modules = (self.recorder, self.audience, self.comping, self.soloist, self.bass, self.drums)
        for mod in modules:
            mod.run()
        try:
            time.sleep(duration_seconds)
        finally:
            for mod in reversed(modules):
                mod.stop()
        bars = max(1, len(self.recorder.committed_ticks) // self.lead_sheet.beats_per_bar)
        return self.summarize(bars=bars)

    def summarize(self, bars: int) -> dict:
        losses = evaluate_session_losses(self.recorder, self.lead_sheet)
        credits = attribute_applause_via_grin(self.recorder.applauses)
        comp_total_opportunities = self.comping.voicing_count + self.comping.silence_count
        silence_ratio = (
            round(self.comping.silence_count / comp_total_opportunities, 3)
            if comp_total_opportunities > 0
            else 0.0
        )
        return {
            "title": self.lead_sheet.title,
            "bars": bars,
            "bpm": self.bpm,
            "total_ticks": len(self.recorder.committed_ticks),
            "committed_bass_notes": len(self.recorder.committed_bass),
            "committed_solo_notes": len([n for n in self.recorder.committed_solo if not n.is_rest]),
            "committed_comping_voicings": len(self.recorder.committed_comping),
            "comping_silence_ratio": silence_ratio,
            "drift_warnings": len(self.recorder.drift_warnings),
            "forward_repairs": self.soloist.repair_count,
            "comping_repair_adapters": self.comping.repair_adapter_count,
            "bass_vetoes": len(self.recorder.vetoes),
            "solo_revokes": self.recorder.solo_revokes,
            "comping_revokes": self.recorder.comping_revokes,
            "applause_events": len(self.recorder.applauses),
            "attention_shifts": len(self.recorder.attention_shifts),
            "losses": losses,
            "grin_attributed_credits": credits,
        }
