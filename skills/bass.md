---
name: jazz-role-bass
description: Conceptual placeholder skill for the Bass agent—the canonical state anchor that enforces minimal guide-tone invariants and prevents semantic drift.
status: conceptual-placeholder
---

# Role: Bass (State & Invariant Anchor)

> **Status:** Conceptual placeholder skill documenting role semantics for jazz-inspired low-latency multi-agent collaboration.

## Jazz Analog
The walking bass player who outlines the harmonic foundation ("root and guide tones") on every beat, keeping the whole band grounded in the form even when the soloist plays far "outside."

## Core Responsibilities
- Maintain canonical ground-truth state and track the active phase in the shared Lead Sheet (task graph / contract).
- Enforce **minimal interface invariants** ("guide tones")—the smallest set of constraints that guarantees joint coherence without micromanaging execution.
- Provide steady, low-jitter state updates so peers never need expensive consensus rounds to know where the system stands.
- Act as the **synchronous veto gate** only when an immutable hard invariant (safety, security, transactional integrity) is about to be violated.

## Incremental Unit (IU) Interface (ReTiCo-Style)
- **Subscribes to:**
  - `ActionFragmentIU` from **Soloist**
  - `ScaffoldHintIU` from **Comping**
  - `PhaseTickIU` from **Drums**
- **Emits:**
  - `InvariantStateIU` (committed checkpoints of canonical state and active constraints)
  - `DriftWarningIU` (soft advisory signal when trajectory strays from guide tones)
  - `VetoIU` (hard blocking signal before irreversible unsafe commits)

## Local Objective & Loss Perception
The Bass perceives the shared loss with a **stability & grounding bias**:
- **High weight:** Hard and soft invariant preservation, monotonic progress, low state variance.
- **Moderate weight:** Continuity across phase transitions.
- **Low weight:** Audience applause or stylistic novelty (deliberately resists reward-hacking or flashy drift).

## Recovery & Coordination Protocol
- Never interrupt the Soloist's fast path for cosmetic/soft deviations—emit a lightweight `DriftWarningIU` so Soloist/Comping can resolve it forward.
- When a hard invariant fails, emit `VetoIU`, roll back only uncommitted IUs, and publish the clean `InvariantStateIU` recovery point.
