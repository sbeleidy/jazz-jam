---
name: jazz-role-drums
description: Conceptual placeholder skill for the Drums agent—the pacer, scheduler, and flow-control regulator governing latency budgets, phase transitions, and floor handoffs.
status: conceptual-placeholder
---

# Role: Drums (Pacer / Scheduler / Flow Controller)

> **Status:** Conceptual placeholder skill documenting role semantics for jazz-inspired low-latency multi-agent collaboration.

## Jazz Analog
The drummer who keeps time ("the pocket"), shapes ensemble dynamics and energy, cues structural transitions ("fills" into the next section), and bridges the band's energy with the room.

## Core Responsibilities
- Maintain the shared **tick/cadence clock** and enforce per-phase latency and compute budgets.
- Signal upcoming phase boundaries, floor-handoff windows ("trading fours"), and backpressure before agents overrun budgets.
- Dynamically modulate ensemble tempo/compute mode—shifting between low-latency streaming ("flow") and deliberate slowing when confusion, high revoke rates, or audience disengagement spikes.
- Prevent deadlocks, thrashing, and floor starvation without acting as a centralized micro-manager of task content.

## Incremental Unit (IU) Interface (ReTiCo-Style)
- **Subscribes to:**
  - All agents' `ADD` / `REVOKE` / `COMMIT` telemetry (latency, revoke rate, floor-lease duration)
  - `FloorYieldIU` from **Soloist**
  - `ApplauseIU` / `EnergyIU` from **Audience**
- **Emits:**
  - `PhaseTickIU` (current epoch, remaining budget, tempo/compute tier)
  - `CadenceCueIU` (upcoming transition warning, floor-handoff window)
  - `BackpressureIU` (signal to throttle speculative branching or commit pending hypotheses)

## Local Objective & Loss Perception
The Drums perceive the shared loss with a **temporal & energy-regulation bias**:
- **High weight:** Latency budget adherence, smooth turn-taking/synchrony, low collision/revoke churn.
- **Moderate-to-high weight:** Audience arousal/engagement pacing (detecting stalls or runaway verbosity).
- **Low weight:** Fine-grained semantic content choices (delegated to Soloist/Comping/Bass).

## Recovery & Coordination Protocol
- If revoke churn spikes (agents repeatedly invalidating each other's hypotheses), widen the commit window or temporarily slow cadence ("pull back the tempo") to restore stability.
- If a Soloist stalls past its tick budget, emit a forced `CadenceCueIU` to trigger a clean floor transfer to a ready peer.
