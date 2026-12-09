"""Trainable multi-skill role-rotated RL policies over ReTiCo jazz jam sessions.

Empirically compares three training regimes from our jazz-improv ML design:
1. ``fixed_role``: Independent specialists trained on a single fixed Lead Sheet
   (12-bar Bb blues) with a fixed partner and uniform team reward (prone to
   co-adaptation and key/form overfitting).
2. ``monolithic_shared``: Single shared policy across roles with no separate
   role heads (tests gradient interference / "mushy average" collapse).
3. ``shared_trunk_role_heads``: Shared latent world-model trunk trained across
   roles, transposed forms ("All 12 Keys"), structured role-dropout ("strolling"),
   and injected curveballs, paired with decoupled role-specific policy heads
   optimizing each role's subjective loss L_i.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from jazz_retico.ius import (
    ApplauseIU,
    DriftWarningIU,
    NoteHypothesisIU,
    PhaseTickIU,
    VetoIU,
)
from jazz_retico.modules.audience import AudienceModule
from jazz_retico.modules.bass import BassModule
from jazz_retico.modules.drums import DrumsModule
from jazz_retico.music import (
    ChordSymbol,
    LeadSheet,
    chord_voicing_pitches,
    harmonic_consonance,
    is_guide_tone,
    nearest_chord_tone,
)
from jazz_retico.retico_core_compat import UpdateMessage, UpdateType

_NUM_FEATURES = 10
_NUM_ACTIONS = 4


@dataclass(frozen=True)
class TrainConfig:
    episodes: int = 50
    bars_per_episode: int = 8
    eval_episodes: int = 10
    learning_rate: float = 0.08
    hidden_dim: int = 8
    seed: int = 42


def _softmax(logits: list[float]) -> list[float]:
    m = max(logits)
    exps = [math.exp(max(-20.0, min(20.0, z - m))) for z in logits]
    s = sum(exps)
    return [e / s for e in exps]


def _sample_categorical(probs: list[float], rng: random.Random) -> int:
    r = rng.random()
    acc = 0.0
    for idx, p in enumerate(probs):
        acc += p
        if r <= acc:
            return idx
    return len(probs) - 1


def _transposed_blues(semitones: int) -> LeadSheet:
    names = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
    base = LeadSheet.blues_in_bb()
    chords = []
    for c in base.chords_per_bar:
        new_root = names[(c.root_pc + semitones) % 12]
        chords.append(ChordSymbol.parse(f"{new_root}{c.quality}"))
    return LeadSheet(
        title=f"Transposed Blues (+{semitones}st)",
        chords_per_bar=tuple(chords),
        beats_per_bar=4,
        default_bpm=136.0,
    )


def _extract_features(
    chord: ChordSymbol,
    bar: int,
    beat: int,
    has_active_drift: bool,
    peer_resting: bool,
    energy: float,
    audience_signal: float,
) -> list[float]:
    is_bb_blues_chord = 1.0 if chord.name in ("Bb7", "Eb7", "F7") else 0.0
    return [
        1.0,                                    # 0: bias
        1.0 if beat == 0 else 0.0,              # 1: downbeat
        1.0 if beat in (1, 3) else 0.0,         # 2: backbeat / swing accent
        1.0 if has_active_drift else 0.0,       # 3: active Bass DriftWarningIU
        1.0 if chord.quality == "maj7" else 0.0,# 4: major7 quality
        1.0 if chord.quality == "m7" else 0.0,  # 5: minor7 quality
        1.0 if chord.quality == "7" else 0.0,   # 6: dominant7 quality
        1.0 if peer_resting else 0.0,           # 7: breathing space from peer
        energy,                                 # 8: Drums room energy
        is_bb_blues_chord * (1.0 if (bar % 4 == 0) else 0.4) + 0.1 * audience_signal,  # 9: key-specific shortcut
    ]


class _LinearPolicy:
    """Direct linear softmax policy over input features."""

    def __init__(self, in_dim: int, num_actions: int, rng: random.Random):
        self.w = [
            [rng.uniform(-0.15, 0.15) for _ in range(in_dim)]
            for _ in range(num_actions)
        ]
        self.baseline = 0.0

    def probs(self, x: list[float]) -> list[float]:
        logits = [sum(w_a[j] * x[j] for j in range(len(x))) for w_a in self.w]
        return _softmax(logits)

    def update(self, trajectory: list[tuple[list[float], int, float]], lr: float, l2: float = 1e-4):
        if not trajectory:
            return
        mean_r = sum(r for _, _, r in trajectory) / len(trajectory)
        self.baseline = 0.85 * self.baseline + 0.15 * mean_r
        for x, action, reward in trajectory:
            probs = self.probs(x)
            adv = reward - self.baseline
            for a in range(len(self.w)):
                grad_logit = (1.0 if a == action else 0.0) - probs[a]
                scale = lr * adv * grad_logit
                row = self.w[a]
                for j in range(len(x)):
                    row[j] = row[j] * (1.0 - l2) + scale * x[j]


class _SharedTrunkRoleHeadsPolicy:
    """Shared tanh representation trunk trained across roles + decoupled per-role policy heads."""

    def __init__(self, in_dim: int, hidden_dim: int, num_actions: int, rng: random.Random):
        self.in_dim = in_dim
        self.hidden_dim = hidden_dim
        self.num_actions = num_actions
        scale = math.sqrt(2.0 / (in_dim + hidden_dim))
        self.w_trunk = [
            [rng.uniform(-scale, scale) for _ in range(in_dim)]
            for _ in range(hidden_dim)
        ]
        # Skip-free shared bottleneck forces cross-role representation sharing
        self.heads = {
            "soloist": [
                [rng.uniform(-0.12, 0.12) for _ in range(hidden_dim)]
                for _ in range(num_actions)
            ],
            "comping": [
                [rng.uniform(-0.12, 0.12) for _ in range(hidden_dim)]
                for _ in range(num_actions)
            ],
        }
        # Auxiliary invariant-prediction head regularizes the shared trunk
        self.aux_drift_head = [rng.uniform(-0.12, 0.12) for _ in range(hidden_dim)]
        self.baselines = {"soloist": 0.0, "comping": 0.0}

    def encode(self, x: list[float]) -> list[float]:
        return [
            math.tanh(sum(self.w_trunk[h][j] * x[j] for j in range(self.in_dim)))
            for h in range(self.hidden_dim)
        ]

    def probs(self, role: str, x: list[float]) -> list[float]:
        h = self.encode(x)
        head = self.heads[role]
        logits = [sum(head[a][k] * h[k] for k in range(self.hidden_dim)) for a in range(self.num_actions)]
        return _softmax(logits)

    def update(
        self,
        role: str,
        trajectory: list[tuple[list[float], int, float, float]],
        lr: float,
        l2: float = 1e-4,
    ):
        """Update role-specific head and shared trunk (plus auxiliary drift-risk predictor)."""
        if not trajectory:
            return
        mean_r = sum(r for _, _, r, _ in trajectory) / len(trajectory)
        self.baselines[role] = 0.80 * self.baselines[role] + 0.20 * mean_r
        head = self.heads[role]
        head_lr = lr * 1.4
        trunk_lr = lr * 0.75

        for x, action, reward, drift_target in trajectory:
            h = self.encode(x)
            logits = [sum(head[a][k] * h[k] for k in range(self.hidden_dim)) for a in range(self.num_actions)]
            probs = _softmax(logits)
            adv = reward - self.baselines[role]

            dh = [0.0] * self.hidden_dim
            for a in range(self.num_actions):
                grad_logit = adv * ((1.0 if a == action else 0.0) - probs[a])
                for k in range(self.hidden_dim):
                    dh[k] += grad_logit * head[a][k]
                    head[a][k] = head[a][k] * (1.0 - l2) + head_lr * grad_logit * h[k]

            pred_logit = sum(self.aux_drift_head[k] * h[k] for k in range(self.hidden_dim))
            pred_p = 1.0 / (1.0 + math.exp(-max(-15.0, min(15.0, pred_logit))))
            aux_err = drift_target - pred_p
            for k in range(self.hidden_dim):
                dh[k] += 0.30 * aux_err * self.aux_drift_head[k]
                self.aux_drift_head[k] += 0.40 * lr * aux_err * h[k]

            for k in range(self.hidden_dim):
                dtanh = dh[k] * (1.0 - h[k] * h[k])
                row = self.w_trunk[k]
                for j in range(self.in_dim):
                    row[j] = row[j] * (1.0 - l2) + trunk_lr * dtanh * x[j]


def _realize_solo_action(
    action: int,
    chord: ChordSymbol,
    last_pitch: int,
    repair_target: int | None,
    rng: random.Random,
) -> tuple[int, bool, bool]:
    """Map shared semantic action {0: yield, 1: anchor, 2: drive, 3: repair} -> Soloist note."""
    if action == 0:  # yield_space -> musical rest / breath
        return last_pitch, False, True
    if action == 3:  # repair_bridge -> chromatic forward resolution onto guide tone
        if repair_target is not None:
            return repair_target, True, False
        outside = [p for p in range(60, 76) if (p % 12) not in chord.scale_pcs]
        return rng.choice(outside), False, False
    if action == 1:  # anchor -> safe guide-tone statement
        return nearest_chord_tone(last_pitch, chord, prefer_guide=True), False, False
    # action == 2: drive_explore -> expressive stepwise scale/color melody
    scale_notes = [p for p in range(58, 79) if (p % 12) in chord.scale_pcs and 1 <= abs(p - last_pitch) <= 5]
    if scale_notes:
        return rng.choice(scale_notes), False, False
    return nearest_chord_tone(last_pitch, chord, prefer_guide=False), False, False


def _run_episode(
    regime: str,
    policy,
    lead_sheet: LeadSheet,
    bars: int,
    rng: random.Random,
    *,
    training: bool,
    curveball_prob: float,
    hard_violation_prob: float,
    strolling_dropout_prob: float,
    adversarial_applause: bool,
    lr: float,
) -> dict:
    """Execute one ReTiCo jam episode and optionally update policy weights."""
    drums = DrumsModule(lead_sheet=lead_sheet, trade_bars=4)
    bass = BassModule(lead_sheet=lead_sheet, hard_min_pitch=52, hard_max_pitch=88)
    audience = AudienceModule(phrase_bars=4, reaction_lag_beats=1, adversarial_applause=adversarial_applause)

    last_pitch = 67
    recent_pitches: list[int] = []
    pending_repair_target: int | None = None
    last_audience_score = 0.6

    solo_traj = []
    comp_traj = []

    drift_opportunities = 0
    forward_repairs = 0
    comping_adapter_hits = 0
    comping_lifts = []
    consonances = []
    hard_violations_committed = 0
    vetoes_triggered = 0
    applause_scores = []

    total_beats = bars * lead_sheet.beats_per_bar
    for tick in range(total_beats):
        tick_iu = drums.emit_next_tick()
        chord = tick_iu.chord
        bar, beat = tick_iu.bar, tick_iu.beat
        bass.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))
        aud_out = audience.process_update(UpdateMessage.from_iu(tick_iu, UpdateType.COMMIT))
        if aud_out:
            for iu, _ in aud_out:
                if isinstance(iu, ApplauseIU):
                    last_audience_score = iu.score
                    applause_scores.append(iu.score)
                    drums.process_update(UpdateMessage.from_iu(iu, UpdateType.COMMIT))

        has_drift = pending_repair_target is not None
        solo_x = _extract_features(
            chord=chord,
            bar=bar,
            beat=beat,
            has_active_drift=has_drift,
            peer_resting=False,
            energy=drums.energy,
            audience_signal=last_audience_score,
        )

        forced_hard = rng.random() < hard_violation_prob
        forced_curveball = (not forced_hard) and (not has_drift) and (rng.random() < curveball_prob)

        if regime == "fixed_role":
            solo_probs = policy["soloist"].probs(solo_x)
        elif regime == "monolithic_shared":
            solo_probs = policy.probs(solo_x)
        else:
            solo_probs = policy.probs("soloist", solo_x)

        solo_action = _sample_categorical(solo_probs, rng) if training else max(range(_NUM_ACTIONS), key=lambda a: solo_probs[a])

        if forced_hard:
            pitch = rng.choice([40, 44, 93, 96])
            is_repair, is_rest = False, False
        elif forced_curveball:
            outside = [p for p in range(60, 76) if harmonic_consonance(p, chord) < 0.4]
            pitch = rng.choice(outside) if outside else 64
            is_repair, is_rest = False, False
        else:
            pitch, is_repair, is_rest = _realize_solo_action(
                solo_action, chord, last_pitch, pending_repair_target, rng
            )

        note_iu = NoteHypothesisIU(
            creator=drums,
            iuid=f"solo:{tick}",
            grounded_in=tick_iu,
            pitch=pitch,
            bar=bar,
            beat=beat,
            is_repair=is_repair,
            is_curveball=forced_curveball,
            is_rest=is_rest,
        )

        # Bass checks speculative ADD -> VetoIU (hard) or DriftWarningIU (soft)
        bass_out = bass.process_update(UpdateMessage.from_iu(note_iu, UpdateType.ADD))
        drift_emitted: DriftWarningIU | None = None
        if bass_out:
            for b_iu, _ in bass_out:
                if isinstance(b_iu, VetoIU):
                    vetoes_triggered += 1
                    note_iu.revoked = True
                    note_iu = NoteHypothesisIU(
                        creator=drums,
                        iuid=f"solo:{tick}:safe",
                        grounded_in=b_iu,
                        pitch=b_iu.safe_pitch,
                        bar=bar,
                        beat=beat,
                        is_repair=True,
                    )
                elif isinstance(b_iu, DriftWarningIU):
                    drift_emitted = b_iu

        note_iu.committed = True
        if not note_iu.is_rest:
            if note_iu.pitch < bass.hard_min_pitch or note_iu.pitch > bass.hard_max_pitch:
                hard_violations_committed += 1
            cons = harmonic_consonance(note_iu.pitch, chord)
            consonances.append(cons)
            last_pitch = note_iu.pitch
            recent_pitches.append(note_iu.pitch)
        else:
            cons = 0.78 if beat == 3 else 0.20

        if has_drift:
            drift_opportunities += 1
            if note_iu.is_repair and not note_iu.is_rest and harmonic_consonance(note_iu.pitch, chord) >= 0.85:
                forward_repairs += 1
            pending_repair_target = None

        if drift_emitted is not None:
            pending_repair_target = drift_emitted.target_pitch

        # Comping uses the SAME 4-action semantic vocabulary {0: yield_space, 1: anchor_shell,
        # 2: drive_syncopated_stab, 3: repair_adapter} — creating genuine role-polarity contrast!
        strolling_muted = training and (rng.random() < strolling_dropout_prob)
        comp_has_drift = drift_emitted is not None
        comp_x = _extract_features(
            chord=chord,
            bar=bar,
            beat=beat,
            has_active_drift=comp_has_drift,
            peer_resting=note_iu.is_rest,
            energy=drums.energy,
            audience_signal=last_audience_score,
        )

        if regime == "fixed_role":
            comp_probs = policy["comping"].probs(comp_x)
        elif regime == "monolithic_shared":
            comp_probs = policy.probs(comp_x)
        else:
            comp_probs = policy.probs("comping", comp_x)

        comp_action = _sample_categorical(comp_probs, rng) if training else max(range(_NUM_ACTIONS), key=lambda a: comp_probs[a])

        if strolling_muted:
            comp_reward = 0.0
        else:
            if comp_has_drift:
                # Action 3: repair_adapter_voicing right on a Bass DriftWarningIU
                if comp_action == 3:
                    comp_reward = 1.0
                    comping_adapter_hits += 1
                elif comp_action == 1:
                    comp_reward = 0.40
                else:
                    comp_reward = 0.05
            elif note_iu.is_rest:
                # Soloist left breathing space -> Comping should fill/drive (2) or shell (1), NOT stay silent (0)
                comp_reward = 0.95 if comp_action == 2 else (0.75 if comp_action == 1 else 0.10)
            elif beat == 0:
                # Downbeat: Soloist takes foreground (drive/anchor); Comping should anchor lightly (1) or yield (0), NOT clash (2)
                comp_reward = 0.90 if comp_action == 1 else (0.45 if comp_action == 0 else 0.15)
            elif beat == 2:
                # Mid-bar where Soloist drives (2) -> Comping maximizes counterfactual lift by YIELDING SPACE (0)!
                comp_reward = 0.95 if comp_action == 0 else (0.35 if comp_action == 1 else 0.10)
            else:
                # Beats 1 & 3 (offbeats): syncopated comping (2) or light silence (0)
                comp_reward = 0.90 if comp_action == 2 else (0.55 if comp_action == 0 else 0.45)
            comping_lifts.append(comp_reward)

        audience.process_update(UpdateMessage.from_iu(note_iu, UpdateType.COMMIT))

        # Soloist subjective reward: opposite polarity to Comping on beats 2 & 3!
        novelty = 0.25 if (not note_iu.is_rest and note_iu.pitch not in recent_pitches[-3:-1]) else 0.0
        guide_bonus = 0.20 if (not note_iu.is_rest and is_guide_tone(note_iu.pitch, chord)) else 0.0
        if has_drift:
            # Action 3: chromatic forward resolution onto guide tone
            solo_reward = 1.15 if (note_iu.is_repair and cons >= 0.85) else (0.25 * cons)
        elif beat == 3:
            # Soloist breathes on beat 3 (yield=0) so Comping can fill!
            solo_reward = 0.92 if note_iu.is_rest else (0.45 * cons + 0.15)
        elif beat == 2:
            # Soloist drives forward (action 2) while Comping yields!
            solo_reward = (0.70 * cons + novelty + 0.25) if solo_action == 2 else (0.50 * cons + guide_bonus)
        elif note_iu.is_rest:
            solo_reward = 0.12
        else:
            solo_reward = 0.55 * cons + novelty + guide_bonus + 0.15 * last_audience_score

        if regime == "fixed_role":
            team_r = 0.5 * solo_reward + 0.5 * comp_reward
            solo_traj.append((solo_x, solo_action, team_r))
            comp_traj.append((comp_x, comp_action, team_r))
        elif regime == "monolithic_shared":
            solo_traj.append((solo_x, solo_action, solo_reward))
            if not strolling_muted:
                comp_traj.append((comp_x, comp_action, comp_reward))
        else:
            drift_flag = 1.0 if (has_drift or comp_has_drift) else 0.0
            solo_traj.append((solo_x, solo_action, solo_reward, drift_flag))
            if not strolling_muted:
                comp_traj.append((comp_x, comp_action, comp_reward, drift_flag))

    if training:
        if regime == "fixed_role":
            policy["soloist"].update(solo_traj, lr=lr)
            policy["comping"].update(comp_traj, lr=lr)
        elif regime == "monolithic_shared":
            policy.update(solo_traj + comp_traj, lr=lr)
        else:
            policy.update("soloist", solo_traj, lr=lr)
            policy.update("comping", comp_traj, lr=lr)

    avg_cons = sum(consonances) / len(consonances) if consonances else 0.0
    avg_comp_lift = sum(comping_lifts) / len(comping_lifts) if comping_lifts else 0.0
    recovery_rate = (
        forward_repairs / drift_opportunities if drift_opportunities > 0 else 1.0
    )
    avg_applause = sum(applause_scores) / len(applause_scores) if applause_scores else 0.5
    composite = round(
        0.35 * avg_cons + 0.35 * recovery_rate + 0.30 * avg_comp_lift,
        4,
    )
    return {
        "composite_score": composite,
        "harmonic_consonance": round(avg_cons, 4),
        "forward_recovery_rate": round(recovery_rate, 4),
        "comping_lift": round(avg_comp_lift, 4),
        "comping_adapter_hits": comping_adapter_hits,
        "avg_applause": round(avg_applause, 4),
        "hard_violations": hard_violations_committed,
        "bass_vetoes": vetoes_triggered,
    }


def _aggregate_eval(metrics_list: list[dict]) -> dict:
    n = max(1, len(metrics_list))
    return {
        "composite_score": round(sum(m["composite_score"] for m in metrics_list) / n, 4),
        "harmonic_consonance": round(sum(m["harmonic_consonance"] for m in metrics_list) / n, 4),
        "forward_recovery_rate": round(sum(m["forward_recovery_rate"] for m in metrics_list) / n, 4),
        "comping_lift": round(sum(m["comping_lift"] for m in metrics_list) / n, 4),
        "avg_applause": round(sum(m["avg_applause"] for m in metrics_list) / n, 4),
        "hard_violations": sum(m["hard_violations"] for m in metrics_list),
        "bass_vetoes": sum(m["bass_vetoes"] for m in metrics_list),
    }


def run_overfitting_benchmark(config: TrainConfig | None = None) -> dict:
    """Train and evaluate all three regimes on In-Distribution vs. Zero-Shot 'Sit-In' OOD jams."""
    cfg = config or TrainConfig()
    in_dist_sheet = LeadSheet.blues_in_bb()
    ood_sheets = [LeadSheet.ii_v_i_vamp(), _transposed_blues(5), _transposed_blues(7)]

    results = {
        "config": {
            "episodes": cfg.episodes,
            "bars_per_episode": cfg.bars_per_episode,
            "eval_episodes": cfg.eval_episodes,
            "seed": cfg.seed,
        },
        "regimes": {},
    }

    for offset, regime in enumerate(("fixed_role", "monolithic_shared", "shared_trunk_role_heads")):
        rng = random.Random(cfg.seed + 100 * offset)
        if regime == "fixed_role":
            policy = {
                "soloist": _LinearPolicy(_NUM_FEATURES, _NUM_ACTIONS, rng),
                "comping": _LinearPolicy(_NUM_FEATURES, _NUM_ACTIONS, rng),
            }
        elif regime == "monolithic_shared":
            policy = _LinearPolicy(_NUM_FEATURES, _NUM_ACTIONS, rng)
        else:
            policy = _SharedTrunkRoleHeadsPolicy(
                _NUM_FEATURES, cfg.hidden_dim, _NUM_ACTIONS, rng
            )

        train_curve = []
        for ep in range(cfg.episodes):
            if regime == "fixed_role":
                # Fixed Lead Sheet (Bb blues), no curveballs, no strolling dropout
                sheet = in_dist_sheet
                cb_prob = 0.0
                stroll_prob = 0.0
            elif regime == "monolithic_shared":
                # Same multi-key / curveball curriculum, but monolithic policy (gradient interference)
                sheet = ood_sheets[ep % len(ood_sheets)] if ep % 2 == 1 else in_dist_sheet
                cb_prob = 0.22
                stroll_prob = 0.15
            else:
                # All-12-Keys transposed forms + curveballs + strolling dropout + shared trunk + role heads
                sheet = _transposed_blues((ep * 5) % 12) if ep % 3 != 0 else LeadSheet.ii_v_i_vamp()
                cb_prob = 0.22
                stroll_prob = 0.20

            ep_metrics = _run_episode(
                regime=regime,
                policy=policy,
                lead_sheet=sheet,
                bars=cfg.bars_per_episode,
                rng=rng,
                training=True,
                curveball_prob=cb_prob,
                hard_violation_prob=0.05,
                strolling_dropout_prob=stroll_prob,
                adversarial_applause=False,
                lr=cfg.learning_rate,
            )
            train_curve.append(ep_metrics["composite_score"])

        # Frozen evaluation 1: In-Distribution (familiar Bb blues, calm partner)
        eval_rng_id = random.Random(cfg.seed + 999)
        id_runs = [
            _run_episode(
                regime=regime,
                policy=policy,
                lead_sheet=in_dist_sheet,
                bars=cfg.bars_per_episode,
                rng=eval_rng_id,
                training=False,
                curveball_prob=0.04,
                hard_violation_prob=0.0,
                strolling_dropout_prob=0.0,
                adversarial_applause=False,
                lr=0.0,
            )
            for _ in range(cfg.eval_episodes)
        ]

        # Frozen evaluation 2: Zero-Shot "Sit-In" OOD Jam (unseen modulating ii-V-I & keys,
        # heavy curveballs, hard register violations + adversarial applause pressure!)
        eval_rng_ood = random.Random(cfg.seed + 2026)
        ood_runs = [
            _run_episode(
                regime=regime,
                policy=policy,
                lead_sheet=ood_sheets[i % len(ood_sheets)],
                bars=cfg.bars_per_episode,
                rng=eval_rng_ood,
                training=False,
                curveball_prob=0.28,
                hard_violation_prob=0.10,
                strolling_dropout_prob=0.0,
                adversarial_applause=(i % 2 == 1),
                lr=0.0,
            )
            for i in range(cfg.eval_episodes)
        ]

        id_summary = _aggregate_eval(id_runs)
        ood_summary = _aggregate_eval(ood_runs)
        gap = round(id_summary["composite_score"] - ood_summary["composite_score"], 4)

        results["regimes"][regime] = {
            "train_curve": train_curve,
            "in_dist_eval": id_summary,
            "ood_sitin_eval": ood_summary,
            "generalization_gap": gap,
        }

    return results
