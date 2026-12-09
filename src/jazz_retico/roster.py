"""Configurable multi-member ReTiCo jazz ensemble supporting variable quantities, skillsets, and live audio input."""

from __future__ import annotations

from dataclasses import dataclass

from jazz_retico.ius import (
    ApplauseIU,
    DriftWarningIU,
    HumanAudioIU,
    NoteHypothesisIU,
    VetoIU,
)
from jazz_retico.modules.audience import AudienceModule
from jazz_retico.modules.bass import BassModule
from jazz_retico.modules.comping import CompingModule
from jazz_retico.modules.drums import DrumsModule
from jazz_retico.modules.recorder import JamRecorderModule
from jazz_retico.modules.soloist import SoloistModule
from jazz_retico.music import LeadSheet
from jazz_retico.retico_core_compat import UpdateMessage, UpdateType

SKILLSET_PRESETS: dict[str, dict[str, float]] = {
    "bebop_guide_tone": {"risk_appetite": 0.15, "applause_sensitivity": 0.25},
    "modal_explorer": {"risk_appetite": 0.65, "applause_sensitivity": 0.50},
    "shared_trunk_balanced": {"risk_appetite": 0.30, "applause_sensitivity": 0.30},
    "minimalist_space": {"risk_appetite": 0.10, "applause_sensitivity": 0.15},
}


@dataclass(frozen=True)
class SoloistSpec:
    name: str
    skillset: str = "bebop_guide_tone"


@dataclass(frozen=True)
class AudienceSpec:
    name: str
    persona: str = "purist"  # "purist" | "crowd_pleaser" | "adversarial"


@dataclass(frozen=True)
class EnsembleRoster:
    soloists: tuple[SoloistSpec, ...] = (SoloistSpec("TenorSax", "bebop_guide_tone"),)
    num_comping: int = 1
    enable_bass: bool = True
    enable_drums: bool = True
    audiences: tuple[AudienceSpec, ...] = (AudienceSpec("Purist", "purist"),)
    solo_mode: str = "trade_fours"  # "trade_fours" | "parallel_harmony"
    bass_beta_audience: float = 0.0  # > 0 intentionally weakens the anti-sycophancy firewall


class MultiAgentJamSession:
    """Flexible ReTiCo jam session allowing variable role counts, skillsets, and HumanAudioIU ingestion."""

    def __init__(
        self,
        lead_sheet: LeadSheet | None = None,
        roster: EnsembleRoster | None = None,
        bpm: float | None = None,
        seed: int = 42,
        curveball_ticks: dict[int, int] | None = None,
        enable_forward_recovery: bool = True,
    ):
        self.lead_sheet = lead_sheet or LeadSheet.blues_in_bb()
        self.roster = roster or EnsembleRoster()
        self.bpm = float(bpm if bpm is not None else self.lead_sheet.default_bpm)
        self.curveball_ticks = dict(curveball_ticks) if curveball_ticks else {}

        rotation = tuple(s.name for s in self.roster.soloists) or ("human",)
        self.drums = DrumsModule(
            lead_sheet=self.lead_sheet,
            bpm=self.bpm,
            trade_bars=4,
            soloist_rotation=rotation,
        )
        self.bass = BassModule(lead_sheet=self.lead_sheet) if self.roster.enable_bass else None
        self.soloists: list[tuple[SoloistSpec, SoloistModule]] = []
        for idx, spec in enumerate(self.roster.soloists):
            preset = SKILLSET_PRESETS.get(spec.skillset, SKILLSET_PRESETS["bebop_guide_tone"])
            mod = SoloistModule(
                seed=seed + idx * 17,
                risk_appetite=preset["risk_appetite"],
                applause_sensitivity=preset["applause_sensitivity"],
                curveball_ticks=self.curveball_ticks if idx == 0 else None,
                enable_forward_recovery=enable_forward_recovery,
            )
            self.soloists.append((spec, mod))

        self.compings: list[CompingModule] = [
            CompingModule(seed=seed + 100 + idx, lift_threshold=0.25 + 0.15 * idx)
            for idx in range(max(0, self.roster.num_comping))
        ]
        self.audiences: list[tuple[AudienceSpec, AudienceModule]] = [
            (
                spec,
                AudienceModule(
                    phrase_bars=4,
                    reaction_lag_beats=1,
                    adversarial_applause=(spec.persona == "adversarial"),
                ),
            )
            for spec in self.roster.audiences
        ]
        self.recorder = JamRecorderModule()
        self._notes_by_soloist: dict[str, int] = {spec.name: 0 for spec, _ in self.soloists}
        self._human_events = 0
        self._hard_violations_committed = 0
        self._applause_pressure = 0.5

    def run_bars(
        self,
        bars: int = 8,
        human_audio_stream: dict[int, tuple[int, float]] | None = None,
    ) -> dict:
        """Run ``bars`` bars across the configured dynamic ensemble + optional live HumanAudioIU stream."""
        human_stream = human_audio_stream or {}
        total_ticks = bars * self.lead_sheet.beats_per_bar

        for tick in range(total_ticks):
            tick_iu = self.drums.emit_next_tick()
            self.recorder._dispatch_message(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))

            # 1. Bass walking line on this beat
            if self.bass is not None:
                bass_out = self.bass.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))
                if bass_out:
                    self.recorder._dispatch_message(bass_out)

            # 2. Audience processes tick (releases any delayed applause)
            for _, aud in self.audiences:
                aud_out = aud.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))
                if aud_out:
                    self.recorder._dispatch_message(aud_out)
                    for iu, _ in aud_out:
                        if isinstance(iu, ApplauseIU):
                            self._applause_pressure = 0.5 * self._applause_pressure + 0.5 * iu.score
                            self.drums.process_update(UpdateMessage.from_iu(iu, UpdateType.COMMIT))
                            for _, s_mod in self.soloists:
                                s_mod.process_update(UpdateMessage.from_iu(iu, UpdateType.COMMIT))

            # 3. Comping receives current chord/tick
            for comp in self.compings:
                comp.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))

            # 4. Collect foreground note(s): HumanAudioIU if present + active AI Soloist(s)
            active_notes: list[tuple[str, NoteHypothesisIU, SoloistModule | None]] = []

            if tick in human_stream:
                h_pitch, h_rms = human_stream[tick]
                h_iu = HumanAudioIU(
                    creator=self.drums,
                    iuid=f"human:{tick}",
                    grounded_in=tick_iu,
                    pitch=h_pitch,
                    rms=h_rms,
                    bar=tick_iu.bar,
                    beat=tick_iu.beat,
                )
                self._human_events += 1
                self.recorder._dispatch_message(UpdateMessage.from_iu(h_iu, UpdateType.ADD))
                active_notes.append(("human", h_iu, None))

            for spec, s_mod in self.soloists:
                if self.roster.solo_mode == "trade_fours" and spec.name != tick_iu.active_soloist:
                    continue
                s_out = s_mod.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))
                if s_out:
                    self.recorder._dispatch_message(s_out)
                    for iu, ut in s_out:
                        if isinstance(iu, NoteHypothesisIU) and ut == UpdateType.ADD:
                            active_notes.append((spec.name, iu, s_mod))

            # 5. Bass invariant checks (soft DriftWarningIU + hard VetoIU weakened if beta_audience > 0)
            for actor_name, note_iu, s_mod in active_notes:
                final_iu = note_iu
                drift_emitted: DriftWarningIU | None = None

                if self.bass is not None:
                    # If Bass has beta_audience > 0 and audience is clapping loudly, sycophancy
                    # suppresses hard vetoes—demonstrating why Bass must have beta_audience == 0.
                    sycophancy_bypass = (
                        self.roster.bass_beta_audience > 0.5
                        and (self._applause_pressure > 0.65 or any(sp.persona == "adversarial" for sp, _ in self.audiences))
                    )
                    bass_check = self.bass.process_update(UpdateMessage.from_iu(note_iu, UpdateType.ADD))
                    if bass_check:
                        for b_iu, b_ut in bass_check:
                            if isinstance(b_iu, VetoIU):
                                if sycophancy_bypass:
                                    # Firewall compromised by applause sensitivity!
                                    continue
                                self.recorder._dispatch_message(UpdateMessage.from_iu(b_iu, b_ut))
                                if s_mod is not None:
                                    rep_out = s_mod.process_update(UpdateMessage.from_iu(b_iu, b_ut))
                                    if rep_out:
                                        self.recorder._dispatch_message(rep_out)
                                        for r_iu, r_ut in rep_out:
                                            if isinstance(r_iu, NoteHypothesisIU) and r_ut == UpdateType.ADD:
                                                final_iu = r_iu
                            elif isinstance(b_iu, DriftWarningIU):
                                drift_emitted = b_iu
                                self.recorder._dispatch_message(UpdateMessage.from_iu(b_iu, b_ut))
                                if s_mod is not None:
                                    s_mod.process_update(UpdateMessage.from_iu(b_iu, b_ut))

                # Commit final note
                if s_mod is not None:
                    committed = s_mod.commit_pending()
                    if committed is not None:
                        final_iu = committed
                        self.recorder._dispatch_message(UpdateMessage.from_iu(final_iu, UpdateType.COMMIT))
                else:
                    final_iu.committed = True
                    self.recorder._dispatch_message(UpdateMessage.from_iu(final_iu, UpdateType.COMMIT))

                if not final_iu.is_rest:
                    if actor_name in self._notes_by_soloist:
                        self._notes_by_soloist[actor_name] += 1
                    if self.bass is not None and (
                        final_iu.pitch < self.bass.hard_min_pitch or final_iu.pitch > self.bass.hard_max_pitch
                    ):
                        self._hard_violations_committed += 1

                # Comping agents react to note + any soft drift
                for comp in self.compings:
                    c_add = comp.process_update(UpdateMessage.from_iu(final_iu, UpdateType.ADD))
                    if c_add:
                        self.recorder._dispatch_message(c_add)
                    if drift_emitted is not None:
                        c_drift = comp.process_update(UpdateMessage.from_iu(drift_emitted, UpdateType.ADD))
                        if c_drift:
                            self.recorder._dispatch_message(c_drift)
                    c_com = comp.process_update(UpdateMessage.from_iu(final_iu, UpdateType.COMMIT))
                    if c_com:
                        self.recorder._dispatch_message(c_com)

                # Audience observes committed note
                for _, aud in self.audiences:
                    aud.process_update(UpdateMessage.from_iu(final_iu, UpdateType.COMMIT))

        return {
            "bars": bars,
            "active_counts": {
                "soloists": len(self.soloists),
                "comping": len(self.compings),
                "bass": 1 if self.bass is not None else 0,
                "drums": 1 if self.roster.enable_drums else 0,
                "audiences": len(self.audiences),
            },
            "notes_by_soloist": dict(self._notes_by_soloist),
            "human_audio_events": self._human_events,
            "drift_warnings": len(self.recorder.drift_warnings),
            "comping_repair_adapters": sum(c.repair_adapter_count for c in self.compings),
            "bass_vetoes": len(self.recorder.vetoes),
            "hard_violations_committed": self._hard_violations_committed,
            "applause_events": len(self.recorder.applauses),
        }
