"""Shared loss, sparse audience evaluation, subjective role loss perception, and IU-graph credit assignment."""

from __future__ import annotations

from dataclasses import dataclass

from jazz_retico.ius import ApplauseIU
from jazz_retico.music import LeadSheet, harmonic_consonance


@dataclass(frozen=True)
class RoleLossProfile:
    """Weights (alpha, beta, gamma) defining a role's subjective perception of the composite loss."""

    role: str
    alpha_shared: float
    beta_audience: float
    gamma_role: float


DEFAULT_ROLE_PROFILES: dict[str, RoleLossProfile] = {
    "soloist": RoleLossProfile(role="soloist", alpha_shared=0.35, beta_audience=0.35, gamma_role=0.30),
    # Bass intentionally assigns beta_audience = 0.0 as an anti-sycophancy firewall.
    "bass": RoleLossProfile(role="bass", alpha_shared=0.35, beta_audience=0.00, gamma_role=0.65),
    "drums": RoleLossProfile(role="drums", alpha_shared=0.40, beta_audience=0.20, gamma_role=0.40),
    "comping": RoleLossProfile(role="comping", alpha_shared=0.35, beta_audience=0.15, gamma_role=0.50),
}


def attribute_applause_via_grin(
    applauses: list[ApplauseIU],
    decay: float = 0.65,
    max_hops: int = 5,
) -> dict[str, float]:
    """Propagate delayed ApplauseIU scores back along ReTiCo grounded_in / previous_iu provenance links.

    Implements a lightweight TAMER-like decay kernel over the ReTiCo IU DAG so delayed
    external rewards are credited to the exact upstream Soloist, Comping, and Drums IUs.
    """
    credits: dict[str, float] = {}
    for app in applauses:
        # Walk grounded_in chain (causal provenance) and recent previous_iu chain (temporal phrase)
        frontier = [(app.grounded_in, app.score, 0)]
        visited = set()
        while frontier:
            node, weight, hop = frontier.pop(0)
            if node is None or hop >= max_hops or node.iuid in visited:
                continue
            visited.add(node.iuid)
            credits[node.iuid] = round(credits.get(node.iuid, 0.0) + weight, 4)
            next_weight = weight * decay
            if node.grounded_in is not None:
                frontier.append((node.grounded_in, next_weight, hop + 1))
            if node.previous_iu is not None and hop < 2:
                frontier.append((node.previous_iu, next_weight * 0.85, hop + 1))
    return credits


def evaluate_session_losses(
    recorder,
    lead_sheet: LeadSheet,
    profiles: dict[str, RoleLossProfile] | None = None,
) -> dict:
    """Compute shared loss, audience loss, role-local losses, and each agent's subjective loss L_i."""
    role_profiles = profiles or DEFAULT_ROLE_PROFILES

    played_solo = [n for n in recorder.committed_solo if not n.is_rest]
    if played_solo:
        consonances = [
            harmonic_consonance(n.pitch, lead_sheet.chord_at(n.bar, n.beat))
            for n in played_solo
        ]
        dissonance_loss = 1.0 - (sum(consonances) / len(consonances))
        unique_pcs = len({n.pitch % 12 for n in played_solo})
        novelty_loss = max(0.0, 1.0 - min(1.0, unique_pcs / 7.0))
    else:
        dissonance_loss = 1.0
        novelty_loss = 1.0

    total_commits = max(1, len(recorder.committed_solo) + len(recorder.committed_comping))
    total_revokes = recorder.solo_revokes + recorder.comping_revokes
    revoke_churn = min(1.0, total_revokes / total_commits)

    # Shared loss: harmonic coherence + revoke stability + unresolved hard-violation penalty
    shared_loss = round(0.55 * dissonance_loss + 0.30 * revoke_churn + 0.15 * novelty_loss, 4)

    # Sparse external audience loss
    if recorder.applauses:
        avg_applause = sum(a.score for a in recorder.applauses) / len(recorder.applauses)
        audience_loss = round(max(0.0, 1.0 - avg_applause), 4)
    else:
        audience_loss = 0.6

    # Role-specific local losses (each agent's distinct inductive bias)
    solo_role_loss = round(0.6 * novelty_loss + 0.4 * dissonance_loss, 4)
    # Bass cares overwhelmingly about invariant preservation & low variance
    bass_violations = sum(
        1 for n in played_solo if n.pitch < 52 or n.pitch > 88
    )
    bass_role_loss = round(min(1.0, 0.25 * dissonance_loss + 0.75 * (bass_violations / max(1, len(played_solo)))), 4)
    # Drums cares about low revoke churn and balanced energy/pacing
    drums_role_loss = round(0.7 * revoke_churn + 0.3 * (0.2 if not recorder.cadence_cues else 0.0), 4)
    # Comping cares about counterfactual marginal lift (rewards high-lift voicings, penalizes clutter)
    if recorder.committed_comping:
        avg_lift = sum(c.counterfactual_lift for c in recorder.committed_comping) / len(recorder.committed_comping)
        comping_role_loss = round(max(0.0, 1.0 - avg_lift), 4)
    else:
        comping_role_loss = 0.5

    role_losses = {
        "soloist": solo_role_loss,
        "bass": bass_role_loss,
        "drums": drums_role_loss,
        "comping": comping_role_loss,
    }

    subjective_losses = {}
    for role, prof in role_profiles.items():
        l_role = role_losses[role]
        subjective_losses[role] = round(
            prof.alpha_shared * shared_loss
            + prof.beta_audience * audience_loss
            + prof.gamma_role * l_role,
            4,
        )

    return {
        "shared_loss": shared_loss,
        "audience_loss": audience_loss,
        "role_losses": role_losses,
        "subjective_losses": subjective_losses,
    }
