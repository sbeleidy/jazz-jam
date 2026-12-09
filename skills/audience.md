---
name: jazz-role-audience
description: Conceptual placeholder skill for the Audience agent—the sparse, delayed external evaluative signal ("applause") grounding ensemble behavior in holistic outcome quality.
status: conceptual-placeholder
---

# Role: Audience (Sparse External Evaluative Signal)

> **Status:** Conceptual placeholder skill documenting role semantics for jazz-inspired low-latency multi-agent collaboration.

## Jazz Analog
The live audience in the room: they do not dictate individual notes or keep time, but their applause, attention, or restlessness delivers a delayed, holistic signal of whether the music actually moved them and landed its tension-and-release arcs.

## Core Responsibilities
- Observe the ensemble's *committed* trajectory (not every internal speculative micro-step) from an external consumer/user perspective.
- Emit **sparse, delayed evaluative signals**—e.g., applause on earned phrase resolutions, task milestones, or helpful surprises; silence/drop-off on meandering or redundant output; steering cues when user intent shifts.
- Ground the ensemble against "navel-gazing" (perfect internal synchrony that fails actual external utility or delight).
- Serve as either a **real human-in-the-loop signal** (explicit ratings, engagement, acceptance, interruptions) or a **learned preference/reward model** during simulation and training.

## Incremental Unit (IU) Interface (ReTiCo-Style)
- **Subscribes to:**
  - Committed `ActionFragmentIU` outputs from **Soloist** (or joint rendered output stream)
  - `PhaseTickIU` from **Drums** (macro phrase boundaries)
- **Emits:**
  - `ApplauseIU` (sparse scalar or multidimensional goodness signal: utility, coherence, earned surprise)
  - `AttentionShiftIU` (implicit negative/steering signal—impatience, interruption, topic pivot)

## Local Objective & Loss Perception
The Audience does **not** optimize internal ensemble coordination directly; it defines the **external grounding signal**:
- **Rewards:** Holistic task completion, clarity, earned tension-and-resolution (informative progress without chaos), responsiveness.
- **Penalizes:** Latency stalls, repetitive filler, incoherent jumps, or obvious reward-hacking (flashiness without substance).

## Design Guardrail (Anti-Sycophancy)
Because applause is sparse and delayed, agents must **differentially weight** `ApplauseIU`:
- **Soloist & Drums** attend to it moderately to steer energy and relevance.
- **Bass** largely ignores it so hard invariants and truth cannot be traded away for cheap applause.
